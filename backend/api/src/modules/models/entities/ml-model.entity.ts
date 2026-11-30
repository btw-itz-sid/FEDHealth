import {
  Entity,
  PrimaryGeneratedColumn,
  Column,
  CreateDateColumn,
  Index,
} from 'typeorm';

export enum ModelStatus {
  TRAINING = 'training',
  READY = 'ready',
  FAILED = 'failed',
  ARCHIVED = 'archived',
}

@Entity('ml_models')
@Index('UQ_ml_models_single_active', ['isActive'], { unique: true, where: '"isActive" = true' })
export class MlModel {
  @Column('uuid', { nullable: true })
  @Index()
  hospitalId: string | null;
  @PrimaryGeneratedColumn('uuid')
  id: string;

  @Column({ type: 'bytea', nullable: true, select: false })
  artifactBytes: Buffer | null;

  @Column({ type: 'jsonb', nullable: true, select: false })
  artifactMetadata: Record<string, any> | null;

  @Column()
  modelId: string;  // ML service model identifier

  @Column()
  @Index()
  modelVersion: string;

  @Column()
  modelType: string;

  @Column()
  trainingMethod: string;

  @Column('uuid', { nullable: true })
  datasetId: string;

  @Column('uuid', { nullable: true })
  experimentId: string;

  @Column('jsonb')
  featureColumns: string[];

  @Column('jsonb', { nullable: true })
  preprocessingConfig: Record<string, any>;

  @Column('jsonb', { nullable: true })
  trainingConfig: Record<string, any>;

  @Column('jsonb', { nullable: true })
  metrics: Record<string, any>;

  @Column({ nullable: true })
  artifactPath: string;

  @Column({ nullable: true })
  datasetFingerprint: string;

  @Column({
    type: 'enum',
    enum: ModelStatus,
    default: ModelStatus.TRAINING,
  })
  @Index()
  status: ModelStatus;

  @Column({ default: false })
  isActive: boolean;

  // Reviewed and offered as a choice on the assessment form. The active model is the default.
  @Column({ default: false })
  isReleased: boolean;

  @CreateDateColumn()
  createdAt: Date;
}
