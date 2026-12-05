import { BadRequestException, ConflictException, ForbiddenException, GoneException, Injectable, NotFoundException, UnauthorizedException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { DataSource, EntityManager } from 'typeorm';
import { createHash, randomBytes, timingSafeEqual } from 'crypto';
import { Hospital } from '../users/entities/hospital.entity';
import { FederationSession, Participant } from './entities/federation-session.entity';
import { CreateFederationDto, SubmitEvaluationDto, SubmitUpdateDto } from './federation.dto';
import { PROTOCOL, aggregateRound, digest } from './protocol';
import { CLINICAL_PROTOCOL } from './clinical-protocol';
import { IRAQI_PROTOCOL, initializeIraqiParameters } from './iraqi-protocol';
import { IRAQI_RESEARCH_PROTOCOL } from './iraqi-research-protocol';
import { ResearchActor, hospitalScope } from '../../config/research-access';
import { AuditAction, AuditLog } from '../audit/entities/audit-log.entity';
import { ModelsService } from '../models/models.service';
import { mlRequestOptions } from '../../config/security';

const hashKey = (key: string) => createHash('sha256').update(key).digest('hex');
const active = (s: FederationSession) => ['training', 'evaluating'].includes(s.status);

@Injectable()
export class FederationService {
  constructor(private readonly database: DataSource, private readonly models: ModelsService, private readonly config: ConfigService) {}

  async create(dto: CreateFederationDto, actor: ResearchActor) {
    if (actor.role !== 'admin') throw new ForbiddenException();
    if (dto.hospitalIds.length !== 4 || new Set(dto.hospitalIds).size !== 4) throw new BadRequestException('Select four distinct hospitals');
    const participants: Participant[] = [];
    for (const [index, id] of dto.hospitalIds.entries()) {
      const hospital = await this.database.getRepository(Hospital).findOne({ where: { id } });
      if (!hospital) throw new BadRequestException('A selected hospital is unavailable');
      participants.push({ hospitalId: id, name: hospital.name, clientId: index });
    }
    const credentials = participants.map(p => ({ ...p, key: `fhc_${randomBytes(32).toString('hex')}` }));
    const protocol = dto.protocolId === IRAQI_RESEARCH_PROTOCOL.id ? IRAQI_RESEARCH_PROTOCOL : dto.protocolId === IRAQI_PROTOCOL.id ? IRAQI_PROTOCOL : dto.protocolId === CLINICAL_PROTOCOL.id ? CLINICAL_PROTOCOL : PROTOCOL;
    const parameterCount = 'parameterCount' in protocol ? protocol.parameterCount : 'parameterNames' in protocol ? protocol.parameterNames.length : 9;
    const session = await this.database.transaction(async manager => {
      const repository = manager.getRepository(FederationSession);
      const saved = await repository.save(repository.create({ name: dto.name, createdBy: actor.id,
        config: protocol, participants, numRounds: dto.numRounds, currentRound: 1, status: 'training',
        secretHashes: Object.fromEntries(credentials.map(c => [c.hospitalId, hashKey(c.key)])),
        parameters: 'architecture' in protocol ? initializeIraqiParameters(protocol) : Array(parameterCount).fill(0), updates: {}, trainingCounts: {}, evaluations: {}, rounds: [],
        expiresAt: new Date(Date.now() + 6 * 60 * 60 * 1000),
      }));
      await manager.save(AuditLog, { action: AuditAction.ADMIN_ACTION, userId: actor.id,
        resourceType: 'federation', resourceId: saved.id, metadata: { event: 'federation_created', hospitalIds: dto.hospitalIds } });
      return saved;
    });
    return { session: this.view(session, actor), credentials }; // Private keys are returned only once.
  }

  async list(actor: ResearchActor) {
    const scope = hospitalScope(actor);
    const query = this.database.getRepository(FederationSession).createQueryBuilder('f').orderBy('f.createdAt', 'DESC').take(100);
    if (scope) query.where(`EXISTS (SELECT 1 FROM jsonb_array_elements(f.participants) p WHERE p->>'hospitalId' = :hospitalId)`, { hospitalId: scope });
    return (await query.getMany()).map(session => this.view(session, actor, false));
  }

  private async locked<T>(id: string, work: (session: FederationSession, manager: EntityManager) => Promise<T>): Promise<T> {
    return this.database.transaction(async manager => {
      const session = await manager.getRepository(FederationSession).createQueryBuilder('f').addSelect('f.secretHashes')
        .where('f.id = :id', { id }).setLock('pessimistic_write').getOne();
      if (!session) throw new NotFoundException('Federation session not found');
      const result = await work(session, manager);
      await manager.save(FederationSession, session);
      return result;
    });
  }

  private authorize(session: FederationSession, actor: ResearchActor) {
    const scope = hospitalScope(actor);
    if (scope && !session.participants.some(p => p.hospitalId === scope)) throw new NotFoundException('Federation session not found');
  }
  private client(session: FederationSession, token: string): Participant {
    if (!/^fhc_[a-f0-9]{64}$/.test(token)) throw new UnauthorizedException('Invalid client credential');
    const candidate = Buffer.from(hashKey(token), 'hex');
    const participant = session.participants.find(p => {
      const stored = Buffer.from(session.secretHashes[p.hospitalId] || '', 'hex');
      return stored.length === candidate.length && timingSafeEqual(stored, candidate);
    });
    if (!participant) throw new UnauthorizedException('Invalid client credential');
    return participant;
  }
  private expire(session: FederationSession) {
    if (Date.now() > new Date(session.expiresAt).getTime() && active(session)) session.status = 'expired';
  }

  private view(session: FederationSession, actor: ResearchActor, detail = true) {
    this.authorize(session, actor);
    const status = active(session) && Date.now() > new Date(session.expiresAt).getTime() ? 'expired' : session.status;
    const admin = actor.role === 'admin';
    return { id: session.id, name: session.name, status, currentRound: session.currentRound, numRounds: session.numRounds,
      participants: session.participants, receivedCount: Object.keys(session.updates || {}).length,
      evaluatedCount: Object.keys(session.evaluations || {}).length, expiresAt: session.expiresAt, createdAt: session.createdAt,
      modelId: session.modelId, protocolId: session.config.id,
      ...(detail ? { config: session.config, parameters: session.parameters, modelHash: digest(session.parameters),
        submittedHospitalIds: Object.keys(session.updates).filter(id => admin || id === actor.hospitalId),
        trainingCounts: admin ? session.trainingCounts : { [actor.hospitalId!]: session.trainingCounts[actor.hospitalId!] },
        evaluations: admin ? session.evaluations : { [actor.hospitalId!]: session.evaluations[actor.hospitalId!] },
        rounds: admin ? session.rounds.map(({ receipts, ...round }) => round) : [],
        metrics: session.status === 'completed' ? this.metrics(session) : null } : {}),
    };
  }
  async get(id: string, actor: ResearchActor) {
    const session = await this.database.getRepository(FederationSession).createQueryBuilder('f')
      .where('f.id = :id', { id }).getOne();
    if (!session) throw new NotFoundException('Federation session not found');
    return this.view(session, actor);
  }

  async task(id: string, token: string) {
    // One coherent row snapshot is enough. A concurrent update can make this
    // task stale; the mutation endpoint still verifies its round/model hash.
    // Polling must not acquire a write lock or rewrite the session JSON.
    const session = await this.database.getRepository(FederationSession).createQueryBuilder('f')
      .addSelect('f.secretHashes').where('f.id = :id', { id }).getOne();
    if (!session) throw new NotFoundException('Federation session not found');
    const client = this.client(session, token);
    if (Date.now() > new Date(session.expiresAt).getTime()) return { status: 'expired' };
    return { sessionId: id, status: session.status, round: session.currentRound, numRounds: session.numRounds,
      clientId: client.clientId, hospitalId: client.hospitalId, protocol: session.config,
      parameters: session.parameters, baseModelHash: digest(session.parameters),
      submitted: !!session.updates[client.hospitalId], evaluated: !!session.evaluations[client.hospitalId] };
  }

  async submit(id: string, token: string, dto: SubmitUpdateDto) {
    return this.locked(id, async session => {
      const client = this.client(session, token); this.expire(session);
      if (Date.now() > new Date(session.expiresAt).getTime() || ['cancelled', 'expired'].includes(session.status)) throw new GoneException('This federation is no longer accepting updates');
      const norm = Math.sqrt(dto.delta.reduce((sum,value)=>sum+value*value,0));
      if (dto.delta.length !== session.parameters.length || !dto.delta.every(Number.isFinite) || !Number.isFinite(norm) || norm > session.config.clipNorm + 1e-8) {
        throw new BadRequestException('Invalid parameter update or clipping bound exceeded');
      }
      const receipt = digest([dto.round, dto.baseModelHash, dto.numSamples, dto.delta]);
      const historical = session.rounds.find(r => r.roundNumber === dto.round)?.receipts?.[client.hospitalId];
      if (historical) {
        if (historical !== receipt) throw new ConflictException('A different update was already accepted for this round');
        return { accepted: true, duplicate: true, status: session.status, round: session.currentRound };
      }
      if (session.status !== 'training' || dto.round !== session.currentRound || dto.baseModelHash !== digest(session.parameters)) {
        throw new ConflictException('Stale round or starting model; fetch the current task');
      }
      const previous = session.updates[client.hospitalId];
      if (previous && previous.digest !== receipt) throw new ConflictException('An update from this hospital is already accepted');
      if (session.trainingCounts[client.hospitalId] && session.trainingCounts[client.hospitalId] !== dto.numSamples) {
        throw new BadRequestException('Training record count must remain fixed for this session');
      }
      session.trainingCounts[client.hospitalId] = dto.numSamples;
      session.updates[client.hospitalId] = { ...dto, digest: receipt };
      if (Object.keys(session.updates).length === 4) {
        const round = aggregateRound(session);
        session.rounds.push({ ...round, receipts: Object.fromEntries(Object.entries(session.updates).map(([key, value]) => [key, value.digest])) });
        session.parameters = round.evalMetrics.federation_trace.global_after;
        session.updates = {};
        if (session.currentRound === session.numRounds) session.status = 'evaluating';
        else session.currentRound++;
      }
      return { accepted: true, status: session.status, round: session.currentRound };
    });
  }

  async evaluate(id: string, token: string, dto: SubmitEvaluationDto) {
    return this.locked(id, async session => {
      const client = this.client(session, token); this.expire(session);
      if (Date.now() > new Date(session.expiresAt).getTime()) throw new GoneException('Client credentials expired');
      if (!['evaluating', 'completed'].includes(session.status)) throw new ConflictException('Final local evaluation is not open');
      if (dto.counts.reduce((sum, value) => sum + value, 0) !== dto.testCount) throw new BadRequestException('Confusion counts must equal the held-out test count');
      const evaluation = { testCount: dto.testCount, confusionMatrix: [dto.counts.slice(0, 2), dto.counts.slice(2)] };
      const existing = session.evaluations[client.hospitalId];
      if (existing && digest(existing) !== digest(evaluation)) throw new ConflictException('Final evaluation was already recorded');
      session.evaluations[client.hospitalId] = evaluation;
      if (Object.keys(session.evaluations).length === 4) session.status = 'completed';
      return { accepted: true, status: session.status };
    });
  }

  private metrics(session: FederationSession) {
    const counts = [0, 0, 0, 0];
    Object.values(session.evaluations).forEach(e => e.confusionMatrix.flat().forEach((value, i) => { counts[i] += value; }));
    const [tn, fp, fn, tp] = counts, total = tn + fp + fn + tp;
    const precision = tp / (tp + fp || 1), recall = tp / (tp + fn || 1);
    const specificity=tn/(tn+fp||1),negativePrecision=tn/(tn+fn||1),negativeF1=2*negativePrecision*specificity/(negativePrecision+specificity||1);
    const positiveF1=2*precision*recall/(precision+recall||1);
    return { accuracy: (tn + tp) / (total || 1), precision, recall, specificity, balanced_accuracy:(recall+specificity)/2,
      f1_score:positiveF1, negative_precision:negativePrecision, negative_f1:negativeF1, macro_f1:(positiveF1+negativeF1)/2,
      confusion_matrix: [[tn, fp], [fn, tp]], num_test_samples: total,
      num_train_samples: Object.values(session.trainingCounts).reduce((sum, n) => sum + n, 0),
      evaluation_protocol: 'hospital_local_holdout_counts_v1', evaluation_source: 'client_reported_counts',
      model_profile: session.config.id, decision_threshold: session.config.decisionThreshold,
      evaluation_limitations: 'Clients report local held-out confusion counts. No centrally verified patient data, pooled ROC-AUC, secure aggregation or clinical validation.' };
  }
  async cancel(id: string, actor: ResearchActor) {
    if (actor.role !== 'admin') throw new ForbiddenException();
    return this.locked(id, async (session, manager) => {
      if (!active(session)) throw new ConflictException('Only active sessions can be cancelled');
      session.status = 'cancelled';
      await manager.save(AuditLog, { action: AuditAction.ADMIN_ACTION, userId: actor.id, resourceType: 'federation', resourceId: id, metadata: { event: 'federation_cancelled' } });
      return this.view(session, actor);
    });
  }
  async register(id: string, actor: ResearchActor) {
    if (actor.role !== 'admin') throw new ForbiddenException();
    return this.locked(id, async session => {
      if (session.status !== 'completed') throw new ConflictException('All hospitals must complete training and held-out evaluation first');
      if (!session.modelId) {
        const response = await fetch(`${this.config.get('ML_SERVICE_URL', 'http://127.0.0.1:8000')}/api/v1/ml/models/from-federation`, {
          ...mlRequestOptions(this.config), method: 'POST', body: JSON.stringify({ session_id: id, protocol_id: session.config.id,
            parameters: session.parameters, num_rounds: session.numRounds, metrics: this.metrics(session) }),
        });
        if (!response.ok) throw new BadRequestException('The ML service could not register this global model; retry after checking service health');
        const model = await response.json();
        await this.models.register({ modelId: model.model_id, modelVersion: model.model_version, modelType: model.model_type,
          trainingMethod: 'fedavg', trainingConfig: model.training_config, metrics: model.metrics,
          featureColumns: model.feature_columns, datasetFingerprint: model.dataset_fingerprint });
        session.modelId = model.model_id;
      }
      return this.view(session, actor);
    });
  }
}
