import { enumFilter, pagination } from '../../config/query-validation';
import { ResearchActor, hospitalScope, assertHospitalAccess } from '../../config/research-access';
import { mlRequestOptions } from '../../config/security';
import {
  Injectable,
  OnModuleInit,
  OnApplicationBootstrap,
  OnModuleDestroy,
  ForbiddenException,
  NotFoundException,
  BadRequestException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { ConfigService } from '@nestjs/config';
import {
  Experiment,
  ExperimentRound,
  ExperimentStatus,
  TrainingMethod,
  PartitionType,
} from './entities/experiment.entity';
import { Dataset, DatasetStatus } from '../datasets/entities/dataset.entity';
import { DatasetsService } from '../datasets/datasets.service';
import { AuditService } from '../audit/audit.service';
import { AuditAction } from '../audit/entities/audit-log.entity';
import { ModelsService } from '../models/models.service';
import { CreateExperimentDto } from './dto/experiment.dto';

const DP_DEFAULTS = { epsilon: 1.0, delta: 1e-5, clipNorm: 1.0 };

@Injectable()
export class ExperimentsService implements OnModuleInit, OnModuleDestroy, OnApplicationBootstrap {
  private worker?: ReturnType<typeof setTimeout>;
  private working = false;
  private stopping = false;
  private readonly mlServiceUrl: string;

  constructor(
    @InjectRepository(Experiment)
    private readonly experimentRepository: Repository<Experiment>,
    @InjectRepository(ExperimentRound)
    private readonly roundRepository: Repository<ExperimentRound>,
    @InjectRepository(Dataset)
    private readonly datasetRepository: Repository<Dataset>,
    private readonly configService: ConfigService,
    private readonly auditService: AuditService,
    private readonly modelsService: ModelsService,
    private readonly datasetsService: DatasetsService,
  ) {
    this.mlServiceUrl = this.configService.get<string>(
      'ML_SERVICE_URL',
      'http://localhost:8000',
    );
  }

  async create(dto: CreateExperimentDto, userId: string, actor?: ResearchActor) {
    const scope = actor ? hospitalScope(actor) : undefined;
    const hospitalSources: Dataset[] = [];
    if (dto.hospitalDatasetIds) {
      if (dto.hospitalDatasetIds.length !== 4 || new Set(dto.hospitalDatasetIds).size !== 4) {
        throw new BadRequestException('Assign four distinct datasets to Hospital A–D');
      }
      if (dto.trainingMethod !== TrainingMethod.FEDAVG || dto.optimizeModel || dto.numClients !== 4 || dto.partitionType !== PartitionType.IID) {
        throw new BadRequestException('Four separate hospital datasets require FedAvg, four clients and fixed settings without repartitioning');
      }
      if (dto.datasetId !== dto.hospitalDatasetIds[0]) {
        throw new BadRequestException('The primary dataset must match Hospital A');
      }
      for (const id of dto.hospitalDatasetIds) {
        const source = await this.datasetRepository.findOne({ where: { id } });
        if (!source || source.status !== DatasetStatus.VALID) {
          throw new BadRequestException('Every hospital needs an available validated dataset');
        }
        if (actor) assertHospitalAccess(source, actor);
        hospitalSources.push(source);
      }
    }
    const dataset = hospitalSources[0] ?? await this.datasetRepository.findOne({ where: { id: dto.datasetId } });
    if (!dataset) {
      throw new BadRequestException('Dataset not found');
    }
    if (dataset.status !== DatasetStatus.VALID) {
      throw new BadRequestException(`Dataset is not valid (status: ${dataset.status})`);
    }
    if (actor) assertHospitalAccess(dataset, actor);

    const isCentralized = dto.trainingMethod === TrainingMethod.CENTRALIZED;
    let partitionType = dto.partitionType;
    if (isCentralized) {
      if (partitionType && partitionType !== PartitionType.NONE) {
        throw new BadRequestException('Centralized training does not use client partitioning');
      }
      partitionType = PartitionType.NONE;
    } else if (!partitionType || partitionType === PartitionType.NONE) {
      partitionType = PartitionType.IID;
    }

    if (dto.differentialPrivacy && dto.trainingMethod !== TrainingMethod.FEDAVG) {
      throw new BadRequestException('Differential privacy is only supported for FedAvg');
    }
    if (dto.optimizeModel && dto.trainingMethod !== TrainingMethod.CENTRALIZED && (dto.trainingMethod !== TrainingMethod.FEDAVG || dto.differentialPrivacy || partitionType !== PartitionType.IID)) {
      throw new BadRequestException('Automatic tuning requires IID FedAvg without added noise');
    }

    // FedProx and the federated network are variants of the federated method. They are stored
    // in the experiment's configuration snapshot and checked again by the ML service.
    const fedProx = (dto.proximalMu ?? 0) > 0;
    const network = dto.modelFamily === 'mlp';
    if ((fedProx || network || dto.tuneThreshold) && dto.trainingMethod !== TrainingMethod.FEDAVG) {
      throw new BadRequestException('FedProx, the federated network and cutoff selection require federated training');
    }
    if ((fedProx || network || dto.tuneThreshold) && (dto.differentialPrivacy || dto.optimizeModel)) {
      throw new BadRequestException('FedProx, the federated network and cutoff selection cannot be combined with added noise or automatic tuning');
    }
    if (dto.hiddenUnits !== undefined && !network) {
      throw new BadRequestException('Hidden units apply only to the federated network');
    }
    if (dto.dirichletAlpha !== undefined && partitionType !== PartitionType.NON_IID) {
      throw new BadRequestException('The Dirichlet concentration applies only to Non-IID partitions');
    }

    for (const source of hospitalSources.length ? hospitalSources : [dataset]) {
      await this.datasetsService.ensureTrainingFile(source);
    }

    const dpConfig = dto.differentialPrivacy ? { ...DP_DEFAULTS, ...dto.dpConfig } : undefined;

    const experiment = this.experimentRepository.create({
      ...dto,
      hospitalId: scope ?? null,
      partitionType,
      dpConfig,
      createdBy: userId,
      status: ExperimentStatus.QUEUED,
      configSnapshot: { ...dto, partitionType, dpConfig },
    });

    const saved = await this.experimentRepository.save(experiment);

    await this.auditService.log({
      action: AuditAction.EXPERIMENT_CREATED,
      userId,
      resourceType: 'experiment',
      resourceId: saved.id,
      metadata: { trainingMethod: dto.trainingMethod, partitionType },
    });

    this.scheduleWork(); // Wake the database-backed worker without holding this request open.

    return saved;
  }

  async onModuleInit() {
    // A lost HTTP response cannot establish whether the old ML run completed.
    // Keep its history honest rather than leaving it permanently Running.
    await this.experimentRepository.update({ status: ExperimentStatus.RUNNING }, {
      status: ExperimentStatus.FAILED, completedAt: new Date(),
      errorMessage: 'Training was interrupted by a service restart. Start a new run to retry.',
    });
  }

  onApplicationBootstrap() { this.scheduleWork(); }

  onModuleDestroy() { this.stopping = true; if (this.worker) clearTimeout(this.worker); }

  private scheduleWork(delay = 0) {
    if (this.stopping) return;
    if (this.worker) clearTimeout(this.worker);
    this.worker = setTimeout(() => { void this.processQueue().catch(error => {
      console.error('Training queue unavailable:', error.message);
      this.scheduleWork(10000);
    }); }, delay);
  }

  private async processQueue() {
    if (this.stopping) return;
    if (this.working) { this.scheduleWork(1000); return; }
    this.working = true;
    let continueQueue = false;
    try {
      const next = await this.experimentRepository.findOne({ where: { status: ExperimentStatus.QUEUED }, order: { createdAt: 'ASC' } });
      if (!next) return;
      continueQueue = true;
      const dataset = await this.datasetRepository.findOne({ where: { id: next.datasetId } });
      if (!dataset || dataset.status !== DatasetStatus.VALID) {
        await this.experimentRepository.update({ id: next.id, status: ExperimentStatus.QUEUED }, { status: ExperimentStatus.FAILED, completedAt: new Date(), errorMessage: 'The selected dataset is no longer available or valid.' });
        return;
      }
      await this.runExperimentAsync(next.id, dataset);
    } finally { this.working = false; if (continueQueue) this.scheduleWork(); }
  }

  private buildTrainingRequest(experiment: Experiment, datasetFile: string, hospitalSources?: { path: string; name: string }[]) {
    const common = {
      dataset_path: datasetFile,
      random_seed: experiment.randomSeed,
      test_size: experiment.testSize,
      balance_classes: experiment.balanceClasses,
      experiment_id: experiment.id,
      experiment_name: experiment.name,
      optimize: Boolean(experiment.configSnapshot?.optimizeModel),
    };

    if (experiment.trainingMethod === TrainingMethod.CENTRALIZED) {
      return { endpoint: '/api/v1/ml/train/centralized', body: common };
    }

    const dp = experiment.dpConfig || DP_DEFAULTS;
    const snapshot = experiment.configSnapshot ?? {};
    const proximalMu = experiment.trainingMethod === TrainingMethod.FEDAVG ? Number(snapshot.proximalMu) || 0 : 0;
    return {
      endpoint: '/api/v1/ml/train/federated',
      body: {
        ...common,
        ...(hospitalSources ? { hospital_dataset_paths: hospitalSources.map(s => s.path), hospital_names: hospitalSources.map(s => s.name) } : {}),
        training_method: proximalMu > 0 ? 'fedprox' : experiment.trainingMethod,
        proximal_mu: proximalMu,
        model_family: snapshot.modelFamily === 'mlp' ? 'mlp' : 'logistic',
        ...(snapshot.hiddenUnits !== undefined ? { hidden_units: snapshot.hiddenUnits } : {}),
        ...(snapshot.dirichletAlpha !== undefined ? { dirichlet_alpha: snapshot.dirichletAlpha } : {}),
        tune_threshold: Boolean(snapshot.tuneThreshold),
        partition_type: experiment.partitionType,
        num_clients: experiment.numClients,
        num_rounds: experiment.numRounds,
        local_epochs: experiment.localEpochs,
        learning_rate: experiment.learningRate,
        batch_size: experiment.batchSize,
        dp_enabled: experiment.differentialPrivacy,
        dp_epsilon: dp.epsilon,
        dp_delta: dp.delta,
        dp_clip_norm: dp.clipNorm,
        optimize: Boolean(experiment.configSnapshot?.optimizeModel),
      },
    };
  }

  private async runExperimentAsync(experimentId: string, dataset: Dataset) {
    const experiment = await this.experimentRepository.findOne({
      where: { id: experimentId },
    });
    if (!experiment) return;

    if (experiment.status !== ExperimentStatus.QUEUED) return;
    const startedAt = new Date();
    const claimed = await this.experimentRepository.update({ id: experimentId, status: ExperimentStatus.QUEUED }, { status: ExperimentStatus.RUNNING, startedAt });
    if (!claimed.affected) return;
    experiment.status = ExperimentStatus.RUNNING;
    experiment.startedAt = startedAt;

    await this.auditService.log({
      action: AuditAction.EXPERIMENT_STARTED,
      resourceType: 'experiment',
      resourceId: experimentId,
    });

    try {
      const datasetFile = await this.datasetsService.ensureTrainingFile(dataset);
      let hospitalSources: { path: string; name: string }[] | undefined;
      const sourceIds = experiment.configSnapshot?.hospitalDatasetIds;
      if (sourceIds) {
        hospitalSources = [];
        for (const id of sourceIds) {
          const source = id === dataset.id ? dataset : await this.datasetRepository.findOne({ where: { id } });
          if (!source || source.status !== DatasetStatus.VALID) throw new Error('A hospital dataset is no longer valid or available');
          const path = source === dataset ? datasetFile : await this.datasetsService.ensureTrainingFile(source);
          hospitalSources.push({ path, name: source.name });
        }
      }
      const { endpoint, body } = this.buildTrainingRequest(experiment, datasetFile, hospitalSources);
      const response = await fetch(`${this.mlServiceUrl}${endpoint}`, {
        method: 'POST',
        ...mlRequestOptions(this.configService, 3600000),
        body: JSON.stringify(body),
      });

      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        const detail = typeof error.detail === 'string' ? error.detail : JSON.stringify(error.detail);
        throw new Error(detail || `ML service returned ${response.status}`);
      }

      const result = await response.json();

      const current = await this.experimentRepository.findOne({ where: { id: experimentId } });
      if (current?.status === ExperimentStatus.CANCELLED) return;

      const rounds = result.rounds
        ? result.rounds.map((r: any) =>
            this.roundRepository.create({
              experimentId,
              roundNumber: r.round_number,
              trainMetrics: r.train_metrics,
              evalMetrics: r.eval_metrics,
              clientMetrics: r.client_metrics,
              participatingClients: r.participating_clients,
              durationSeconds: r.duration_seconds,
              communicationBytes: r.communication_bytes,
            }),
          )
        : [
            this.roundRepository.create({
              experimentId,
              roundNumber: 1,
              trainMetrics: {
                accuracy: result.metrics.train_accuracy,
                roc_auc: result.metrics.train_roc_auc,
              },
              evalMetrics: result.metrics.validation_metrics
                ? { ...result.metrics.validation_metrics, evaluation_split: result.metrics.validation_metrics.evaluation_split ?? 'validation' }
                : result.metrics,
              durationSeconds: result.metrics.training_duration_seconds,
            }),
          ];
      await this.roundRepository.save(rounds);

      if (result.model_id) {
        await this.modelsService.register({
          modelId: result.model_id,
          modelVersion: result.model_version,
          modelType: result.model_type,
          trainingMethod: result.training_config?.dp_enabled ? 'fedavg_dp' : result.training_method,
          datasetId: experiment.datasetId,
          hospitalId: experiment.hospitalId,
          experimentId,
          featureColumns: result.feature_columns,
          trainingConfig: result.training_config,
          metrics: result.metrics,
          datasetFingerprint: result.dataset_fingerprint,
        });
      }

      experiment.status = ExperimentStatus.COMPLETED;
      experiment.completedAt = new Date();
      experiment.currentRound = rounds.length;
      experiment.modelId = result.model_id;
      experiment.finalMetrics = { ...result.metrics, clients: result.clients };
      if (result.training_config?.optimize) {
        // Preserve the original request in the snapshot, but display what the
        // CV-selected model actually trained with in experiment summaries.
        const resolved = result.training_config;
        experiment.balanceClasses = Boolean(resolved.balance_classes);
        experiment.numRounds = resolved.num_rounds ?? experiment.numRounds;
        experiment.localEpochs = resolved.local_epochs ?? experiment.localEpochs;
        experiment.learningRate = resolved.learning_rate ?? experiment.learningRate;
        experiment.batchSize = resolved.batch_size ?? experiment.batchSize;
        experiment.configSnapshot = { ...experiment.configSnapshot, resolvedTrainingConfig: resolved };
      }
      experiment.durationSeconds =
        (experiment.completedAt.getTime() - experiment.startedAt.getTime()) / 1000;
      await this.experimentRepository.save(experiment);

      await this.auditService.log({
        action: AuditAction.EXPERIMENT_COMPLETED,
        resourceType: 'experiment',
        resourceId: experimentId,
        metadata: { modelId: result.model_id },
      });
    } catch (error) {
      const message =
        (error as Error).message === 'fetch failed'
          ? 'ML service is unreachable'
          : (error as Error).message;
      experiment.status = ExperimentStatus.FAILED;
      experiment.errorMessage = message;
      experiment.completedAt = new Date();
      await this.experimentRepository.save(experiment);

      await this.auditService.log({
        action: AuditAction.EXPERIMENT_FAILED,
        resourceType: 'experiment',
        resourceId: experimentId,
        metadata: { error: message },
      });
    }
  }

  async findAll(options: {
    page?: number;
    limit?: number;
    status?: ExperimentStatus;
    trainingMethod?: TrainingMethod;
  }, actor?: ResearchActor) {
    const { page, limit } = pagination(options);
    enumFilter(options.status, ExperimentStatus, 'status');
    enumFilter(options.trainingMethod, TrainingMethod, 'trainingMethod');
    const skip = (page - 1) * limit;

    const queryBuilder = this.experimentRepository
      .createQueryBuilder('exp')
      .orderBy('exp.createdAt', 'DESC');
    if (actor) { const scope = hospitalScope(actor); if (scope) queryBuilder.andWhere('exp.hospitalId = :hospitalId', { hospitalId: scope }); }

    if (options.status) {
      queryBuilder.andWhere('exp.status = :status', { status: options.status });
    }
    if (options.trainingMethod) {
      queryBuilder.andWhere('exp.trainingMethod = :method', {
        method: options.trainingMethod,
      });
    }

    const [items, total] = await queryBuilder
      .skip(skip)
      .take(limit)
      .getManyAndCount();

    return { items, total, page, limit, totalPages: Math.ceil(total / limit) };
  }

  async findOne(id: string, actor?: ResearchActor) {
    const experiment = await this.experimentRepository.findOne({
      where: { id },
    });
    if (!experiment) throw new NotFoundException('Experiment not found');
    if (actor) assertHospitalAccess(experiment, actor);
    return experiment;
  }

  async getMetrics(id: string, actor?: ResearchActor) {
    const experiment = await this.findOne(id, actor);
    return {
      experimentId: id,
      status: experiment.status,
      finalMetrics: experiment.finalMetrics,
      modelId: experiment.modelId,
      durationSeconds: experiment.durationSeconds,
    };
  }

  async getRounds(id: string, actor?: ResearchActor) {
    await this.findOne(id, actor);
    const rounds = await this.roundRepository.find({
      where: { experimentId: id },
      order: { roundNumber: 'ASC' },
    });
    return { experimentId: id, rounds };
  }

  async cancel(id: string, userId: string, actor?: ResearchActor) {
    const experiment = await this.findOne(id, actor);
    if (experiment.createdBy !== userId) throw new ForbiddenException('Only the creator can cancel this queued run');
    if (experiment.status !== ExperimentStatus.QUEUED) {
      throw new BadRequestException(
        'Only queued runs can be cancelled. A running training job continues until completion.',
      );
    }

    const completedAt = new Date();
    const cancelled = await this.experimentRepository.update({ id, status: ExperimentStatus.QUEUED }, { status: ExperimentStatus.CANCELLED, completedAt });
    if (!cancelled.affected) throw new BadRequestException('This run has already started and can no longer be cancelled');
    experiment.status = ExperimentStatus.CANCELLED;
    experiment.completedAt = completedAt;

    await this.auditService.log({
      action: AuditAction.EXPERIMENT_CANCELLED,
      userId,
      resourceType: 'experiment',
      resourceId: id,
    });

    return experiment;
  }
}
