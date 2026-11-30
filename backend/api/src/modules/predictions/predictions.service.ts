import { enumFilter, pagination } from '../../config/query-validation';
import { mlRequestOptions } from '../../config/security';
import {
  Injectable,
  BadRequestException,
  NotFoundException,
  ServiceUnavailableException,
} from '@nestjs/common';
import { InjectRepository } from '@nestjs/typeorm';
import { Repository } from 'typeorm';
import { ConfigService } from '@nestjs/config';
import { Prediction } from './entities/prediction.entity';
import { AuditService } from '../audit/audit.service';
import { AuditAction } from '../audit/entities/audit-log.entity';
import { CreatePredictionDto } from './dto/prediction.dto';
import { ModelsService } from '../models/models.service';
import { ClinicalPredictionDto } from './dto/clinical-prediction.dto';
import { CLINICAL_FEATURES } from '../federation/clinical-protocol';
import { PROTOCOL } from '../federation/protocol';

@Injectable()
export class PredictionsService {
  private readonly mlServiceUrl: string;

  constructor(
    @InjectRepository(Prediction)
    private readonly predictionRepository: Repository<Prediction>,
    private readonly configService: ConfigService,
    private readonly auditService: AuditService,
    private readonly modelsService: ModelsService,
  ) {
    this.mlServiceUrl = this.configService.get<string>(
      'ML_SERVICE_URL',
      'http://localhost:8000',
    );
  }

  async create(dto: CreatePredictionDto, userId: string) {
    const { modelId, ...features } = dto;
    return this.createFeatures(features, modelId, userId, false);
  }

  async createClinical(dto: ClinicalPredictionDto, userId: string) {
    const { modelId, ...features } = dto;
    return this.createFeatures(features, modelId, userId, true);
  }

  private clinicalModel(model: { featureColumns?: string[] }) {
    const columns = model.featureColumns?.length ? model.featureColumns : PROTOCOL.features;
    const same = (features: string[]) => columns.length === features.length && features.every(name => columns.includes(name));
    if (same(CLINICAL_FEATURES)) return true;
    if (same(PROTOCOL.features)) return false;
    throw new ServiceUnavailableException('The active model has an unsupported input profile. Ask an administrator to review it.');
  }

  async modelInfo() {
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException('No active assessment model is ready.');
    const clinical = this.clinicalModel(active);
    return { modelId: active.modelId, modelVersion: active.modelVersion, trainingMethod: active.trainingMethod,
      inputProfile: clinical ? 'clinical-demographic-v1' : 'pima-v1',
      featureColumns: clinical ? CLINICAL_FEATURES : PROTOCOL.features };
  }

  async evaluateBatch(file: Express.Multer.File | undefined, requestedModel: string, userId: string) {
    if (!file?.buffer?.length || file.buffer.length > 5 * 1024 * 1024 || !/\.(csv|zip)$/i.test(file.originalname)) {
      throw new BadRequestException('Choose a non-empty CSV or CSV-only ZIP no larger than 5 MB');
    }
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException('No active assessment model is ready.');
    if (typeof requestedModel !== 'string' || requestedModel !== active.modelId) {
      throw new BadRequestException('The active model changed. Refresh this page before batch testing.');
    }
    this.clinicalModel(active);
    const form = new FormData();
    form.append('model_id', active.modelId);
    // Send a controlled name; filenames never become server paths or audit fields.
    form.append('file', new Blob([new Uint8Array(file.buffer)]), file.originalname.toLowerCase().endsWith('.zip') ? 'groups.zip' : 'uploaded.csv');
    const options = mlRequestOptions(this.configService);
    const headers = new Headers(options.headers);
    headers.delete('Content-Type'); // fetch supplies the multipart boundary.
    let response: Response;
    try {
      response = await fetch(`${this.mlServiceUrl}/api/v1/ml/predict/batch`, { ...options, headers, method: 'POST', body: form });
    } catch {
      throw new ServiceUnavailableException('Batch evaluation is temporarily unavailable. Try again later.');
    }
    if (!response.ok) {
      if (response.status === 400 || response.status === 413 || response.status === 422) {
        const error = await response.json().catch(() => ({}));
        throw new BadRequestException(typeof error.detail === 'string' ? error.detail.slice(0, 700) : 'Check the CSV schema and ZIP limits.');
      }
      throw new ServiceUnavailableException('The active model could not evaluate this batch.');
    }
    const result = await response.json();
    if (result.model_id !== active.modelId || result.model_version !== active.modelVersion) {
      throw new ServiceUnavailableException('Model metadata differs from the approved version. Ask an administrator to review it.');
    }
    await this.auditService.log({ action: AuditAction.PREDICTION_CREATED, userId, resourceType: 'batch_evaluation',
      metadata: { modelId: active.modelId, modelVersion: active.modelVersion, rows: result.overall.rows, groups: result.groups.length } });
    return result;
  }

  private async createFeatures(features: Record<string, string | number>, requestedModel: string | undefined, userId: string, clinical: boolean) {
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException('Assessments are temporarily unavailable because no active model is ready.');
    if (requestedModel && requestedModel !== active.modelId) throw new BadRequestException('Assessments use the current active model. Refresh the page and try again.');
    if (this.clinicalModel(active) !== clinical) throw new BadRequestException('The active model uses a different input profile. Refresh the assessment form.');
    const modelId = active.modelId;

    let mlResponse: Response;
    try {
      mlResponse = await fetch(`${this.mlServiceUrl}/api/v1/ml/predict${clinical ? '/clinical' : ''}`, {
        method: 'POST',
        ...mlRequestOptions(this.configService),
        body: JSON.stringify({
          ...features,
          model_id: modelId,
        }),
      });
    } catch {
      throw new ServiceUnavailableException('Prediction service is unavailable. Please try again later.');
    }

    if (!mlResponse.ok) {
      throw new ServiceUnavailableException('The assessment model is temporarily unavailable. Please try again later.');
    }

    const mlResult = await mlResponse.json();

    // Persist prediction with ownership
    const prediction = this.predictionRepository.create({
      userId,
      modelId: mlResult.model_id,
      modelVersion: mlResult.model_version,
      trainingMethod: mlResult.training_method,
      inputFeatures: features,
      prediction: mlResult.prediction,
      probability: mlResult.probability,
      riskLevel: mlResult.risk_level,
      disclaimer: mlResult.disclaimer,
    });

    const saved = await this.predictionRepository.save(prediction);

    await this.auditService.log({
      action: AuditAction.PREDICTION_CREATED,
      userId,
      resourceType: 'prediction',
      resourceId: saved.id,
    });

    return saved;
  }

  async findAllByUser(userId: string, options: { page?: number; limit?: number }) {
    const { page, limit } = pagination(options);

    const skip = (page - 1) * limit;

    const [items, total] = await this.predictionRepository.findAndCount({
      where: { userId },
      order: { createdAt: 'DESC' },
      skip,
      take: limit,
    });

    return { items, total, page, limit, totalPages: Math.ceil(total / limit) };
  }

  async findOneByUser(id: string, userId: string) {
    const prediction = await this.predictionRepository.findOne({
      where: { id, userId },  // Ownership check!
    });

    if (!prediction) {
      throw new NotFoundException('Prediction not found');
    }

    return prediction;
  }
}
