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
import { MlModel } from '../models/entities/ml-model.entity';
import { ClinicalPredictionDto } from './dto/clinical-prediction.dto';
import { CLINICAL_FEATURES } from '../federation/clinical-protocol';
import { PROTOCOL } from '../federation/protocol';
import { plainToInstance } from 'class-transformer';
import { validateSync } from 'class-validator';
import { randomUUID } from 'crypto';
import { ComparePredictionsDto } from './dto/compare-predictions.dto';
import { IraqiPredictionDto } from './dto/iraqi-prediction.dto';
import { IRAQI_PROTOCOL } from '../federation/iraqi-protocol';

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
    return this.createFeatures(features, modelId, userId, 'pima-v1');
  }

  async createClinical(dto: ClinicalPredictionDto, userId: string) {
    const { modelId, ...features } = dto;
    return this.createFeatures(features, modelId, userId, 'clinical-demographic-v1');
  }

  async createIraqi(dto: IraqiPredictionDto, userId: string) {
    const {modelId,...features}=dto;
    return this.createFeatures(features,modelId,userId,'iraqi-clinical-v1');
  }

  private modelProfile(model: { featureColumns?: string[] }) {
    const columns = model.featureColumns?.length ? model.featureColumns : PROTOCOL.features;
    const same = (features: string[]) => columns.length === features.length && features.every(name => columns.includes(name));
    if (same(CLINICAL_FEATURES)) return 'clinical-demographic-v1';
    if (same([...IRAQI_PROTOCOL.features])) return 'iraqi-clinical-v1';
    if (same(PROTOCOL.features)) return 'pima-v1';
    throw new ServiceUnavailableException('The active model has an unsupported input profile. Ask an administrator to review it.');
  }

  private describe(model: MlModel) {
    const profile = this.modelProfile(model);
    const metrics = model.metrics ?? {};
    const score = (key: string) => typeof metrics[key] === 'number' ? metrics[key] as number : null;
    // Summary scores only: artifact bytes, weights and training records never leave the registry.
    return { modelId: model.modelId, modelVersion: model.modelVersion, trainingMethod: model.trainingMethod,
      modelType: model.modelType, isDefault: Boolean(model.isActive),
      decisionThreshold: model.metrics?.decision_threshold ?? model.trainingConfig?.decision_threshold ?? model.trainingConfig?.protocol?.decisionThreshold ?? null,
      evaluationProtocol: typeof metrics.evaluation_protocol === 'string' ? metrics.evaluation_protocol : null,
      datasetFingerprint: model.datasetFingerprint ?? null,
      inputProfile: profile,
      explainabilityAvailable: model.trainingConfig?.protocol_id === 'iraqi-research-mlp-fedavg-v2',
      featureColumns: profile === 'clinical-demographic-v1' ? CLINICAL_FEATURES : profile === 'iraqi-clinical-v1' ? IRAQI_PROTOCOL.features : PROTOCOL.features,
      metrics: { accuracy: score('accuracy'), precision: score('precision'), recall: score('recall'),
        f1_score: score('f1_score'), roc_auc: score('roc_auc'), testSamples: score('num_test_samples') } };
  }

  async compare(dto: ComparePredictionsDto, userId: string) {
    const request = plainToInstance(ComparePredictionsDto, dto);
    if (validateSync(request, { whitelist: true, forbidNonWhitelisted: true }).length) {
      throw new BadRequestException('Choose 2-4 different released models, an input profile and valid measurements.');
    }
    const profile = request.inputProfile;
    const expected: string[] = profile === 'clinical-demographic-v1' ? CLINICAL_FEATURES : profile === 'iraqi-clinical-v1' ? [...IRAQI_PROTOCOL.features] : PROTOCOL.features;
    if (Object.keys(request.features).length !== expected.length || Object.keys(request.features).some(key => !expected.includes(key))) {
      throw new BadRequestException('Comparison requires exactly the eight valid PIMA/clinical measurements or the exact Iraqi profile schema.');
    }
    const checked = profile === 'clinical-demographic-v1' ? plainToInstance(ClinicalPredictionDto, request.features) : profile === 'iraqi-clinical-v1' ? plainToInstance(IraqiPredictionDto, request.features) : plainToInstance(CreatePredictionDto, request.features);
    const invalid = validateSync(checked, { whitelist: true, forbidNonWhitelisted: true, forbidUnknownValues: true });
    if (invalid.length || Object.prototype.hasOwnProperty.call(request.features, 'modelId')) {
      throw new BadRequestException('Comparison requires exactly the eight valid PIMA/clinical measurements or the exact Iraqi profile schema.');
    }
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException('No active assessment model is ready.');
    const released = [active, ...await this.modelsService.findReleased()];
    const chosen = request.modelIds.map(id => released.find(model => model.modelId === id && model.status === 'ready'));
    if (chosen.some(model => !model)) throw new BadRequestException('One or more models are no longer released. Refresh the model list.');
    if (chosen.some(model => this.modelProfile(model!) !== profile)) {
      throw new BadRequestException('Compare models that use the same input profile. Clinical and PIMA measurements cannot be mixed.');
    }
    const comparisonId = randomUUID();
    const results = [];
    for (const model of chosen) {
      try {
        const result = await this.createFeatures(request.features, model!.modelId, userId, profile, comparisonId);
        results.push({ model: this.describe(model!), result });
      } catch {
        results.push({ model: this.describe(model!), error: 'This model could not produce a saved estimate. Try again later.' });
      }
    }
    const successful = results.filter(row => row.result);
    return { comparisonId, createdAt: new Date().toISOString(), inputProfile: request.inputProfile,
      inputFeatures: request.features, results,
      agreement: successful.length >= 2 ? successful.every(row => row.result!.prediction === successful[0].result!.prediction) : null,
      notice: 'Same measurements across released research models. Differences do not establish which result is correct. Each successful result is saved only to your account.' };
  }

  /** The default model, with every released model a person may choose instead. */
  async modelInfo() {
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException('No active assessment model is ready.');
    const choices: ReturnType<PredictionsService['describe']>[] = [];
    for (const model of await this.modelsService.findReleased()) {
      // A released model with an unknown input form is left out instead of breaking the page.
      try { choices.push(this.describe(model)); } catch { /* unsupported profile */ }
    }
    return { ...this.describe(active), models: choices };
  }

  /** Resolve the requested model. Only the default or an administrator-released model can serve. */
  private async servingModel(requestedModel: unknown, unavailable: string) {
    const active = await this.modelsService.getActive();
    if (!active || active.status !== 'ready') throw new ServiceUnavailableException(unavailable);
    if (requestedModel === undefined || requestedModel === null || requestedModel === '' || requestedModel === active.modelId) return active;
    const chosen = typeof requestedModel === 'string'
      ? (await this.modelsService.findReleased()).find(model => model.modelId === requestedModel)
      : undefined;
    if (!chosen || chosen.status !== 'ready') {
      throw new BadRequestException('That model is not released for assessments. Refresh the page and choose an available model.');
    }
    return chosen;
  }

  async evaluateBatch(file: Express.Multer.File | undefined, requestedModel: string, userId: string) {
    if (!file?.buffer?.length || file.buffer.length > 5 * 1024 * 1024 || !/\.(csv|zip)$/i.test(file.originalname)) {
      throw new BadRequestException('Choose a non-empty CSV or CSV-only ZIP no larger than 5 MB');
    }
    if (typeof requestedModel !== 'string' || !requestedModel) {
      throw new BadRequestException('Choose a released model before batch testing.');
    }
    const active = await this.servingModel(requestedModel, 'No active assessment model is ready.');
    this.modelProfile(active);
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

  private async createFeatures(features: Record<string, string | number>, requestedModel: string | undefined, userId: string, profile: string, comparisonId?: string) {
    const active = await this.servingModel(requestedModel, 'Assessments are temporarily unavailable because no active model is ready.');
    if (this.modelProfile(active) !== profile) throw new BadRequestException('The chosen model uses a different input profile. Refresh the assessment form.');
    const modelId = active.modelId;

    let mlResponse: Response;
    try {
      const route=profile==='clinical-demographic-v1'?'/clinical':profile==='iraqi-clinical-v1'?'/iraqi':'';
      mlResponse = await fetch(`${this.mlServiceUrl}/api/v1/ml/predict${route}`, {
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
    if (mlResult.model_id !== active.modelId || (active.modelVersion && mlResult.model_version !== active.modelVersion)) {
      throw new ServiceUnavailableException('The assessment was not produced by the chosen model. Ask an administrator to review it.');
    }
    if (typeof mlResult.probability !== 'number' || !Number.isFinite(mlResult.probability) || mlResult.probability < 0 || mlResult.probability > 1
      || ![0, 1].includes(mlResult.prediction) || !['Low', 'Moderate', 'High'].includes(mlResult.risk_level)
      || (mlResult.decision_threshold != null && (typeof mlResult.decision_threshold !== 'number' || !Number.isFinite(mlResult.decision_threshold) || mlResult.decision_threshold < 0 || mlResult.decision_threshold > 1))) {
      throw new ServiceUnavailableException('The model returned an invalid research result. No assessment was saved.');
    }

    // Persist prediction with ownership
    const prediction = this.predictionRepository.create({
      userId,
      modelId: mlResult.model_id,
      modelVersion: mlResult.model_version,
      modelType: mlResult.model_type ?? active.modelType,
      decisionThreshold: mlResult.decision_threshold ?? null,
      comparisonId: comparisonId ?? null,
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

  async explainOwned(id:string,userId:string) {
    const saved=await this.findOneByUser(id,userId);
    const expected=[...IRAQI_PROTOCOL.features];
    if(Object.keys(saved.inputFeatures).length!==expected.length || !expected.every(k=>k in saved.inputFeatures)) {
      throw new BadRequestException('Explainability is available for the frozen Iraqi neural profile.');
    }
    let response:Response;
    try {
      response=await fetch(`${this.mlServiceUrl}/api/v1/ml/predict/iraqi/explain`,{
        ...mlRequestOptions(this.configService,60000),method:'POST',
        body:JSON.stringify({...saved.inputFeatures,model_id:saved.modelId,expected_version:saved.modelVersion,
          expected_probability:saved.probability,expected_prediction:saved.prediction})});
    }catch {throw new ServiceUnavailableException('Explanation service is temporarily unavailable.');}
    if(!response.ok)throw new ServiceUnavailableException('A matching SHAP reference is unavailable for this saved model version.');
    const explanation=await response.json();
    const items=explanation.contributions;
    if(explanation.model_id!==saved.modelId || explanation.model_version!==saved.modelVersion
      || !Number.isFinite(explanation.probability) || Math.abs(explanation.probability-saved.probability)>1e-8
      || !Number.isFinite(explanation.model_probability) || Math.abs(explanation.model_probability-saved.probability)>5.01e-7
      || explanation.prediction!==saved.prediction || !/^[a-f0-9]{64}$/.test(explanation.model_sha256??'')
      || !Number.isFinite(explanation.base_value) || !Array.isArray(items) || items.length!==11
      || new Set(items.map((r:any)=>r.feature)).size!==11
      || !items.every((r:any)=>expected.includes(r.feature) && Number.isFinite(r.shap_value) && r.value===saved.inputFeatures[r.feature])
      || Math.abs(explanation.base_value+items.reduce((s:number,r:any)=>s+r.shap_value,0)-explanation.model_probability)>1e-7) {
      throw new ServiceUnavailableException('Explanation did not match the saved assessment.');
    }
    return {...explanation,assessment_id:saved.id};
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
