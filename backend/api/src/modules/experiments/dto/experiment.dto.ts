import {
  IsString,
  IsOptional,
  IsEnum,
  IsInt,
  IsNumber,
  IsBoolean,
  IsIn,
  Min,
  Max,
  IsUUID,
  ValidateNested,
  MaxLength,
  MinLength,
  IsArray,
  ArrayMinSize,
  ArrayMaxSize,
  ArrayUnique,
} from 'class-validator';
import { Transform, Type } from 'class-transformer';
import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { TrainingMethod, PartitionType } from '../entities/experiment.entity';

export class DpConfigDto {
  @ApiPropertyOptional({ default: 1.0, description: 'Privacy budget per round' })
  @IsOptional()
  @IsNumber()
  @Min(0.05) @Max(100)
  epsilon?: number;

  @ApiPropertyOptional({ default: 1e-5 })
  @IsOptional()
  @IsNumber()
  @Min(1e-10) @Max(0.01)
  delta?: number;

  @ApiPropertyOptional({ default: 1.0, description: 'L2 clipping bound for client updates' })
  @IsOptional()
  @IsNumber()
  @Min(0.01) @Max(100)
  clipNorm?: number;
}

export class CreateExperimentDto {
  @ApiProperty({ example: 'Centralized Baseline v1' })
  @Transform(({ value }: { value: unknown }) => typeof value === 'string' ? value.trim() : value)
  @IsString()
  @MinLength(1)
  @MaxLength(200)
  name: string;

  @ApiPropertyOptional()
  @IsOptional()
  @IsString()
  @MaxLength(2000)
  notes?: string;

  @ApiProperty()
  @IsUUID()
  datasetId: string;

  @ApiPropertyOptional({ description: 'Exactly four distinct datasets in Hospital A–D order', type: [String] })
  @IsOptional()
  @IsArray()
  @ArrayMinSize(4)
  @ArrayMaxSize(4)
  @ArrayUnique()
  @IsUUID('all', { each: true })
  hospitalDatasetIds?: string[];

  @ApiProperty({ enum: TrainingMethod, example: TrainingMethod.CENTRALIZED })
  @IsEnum(TrainingMethod)
  trainingMethod: TrainingMethod;

  @ApiPropertyOptional({ default: 5 })
  @IsOptional()
  @IsInt()
  @Min(2) @Max(20)
  numClients?: number;

  @ApiPropertyOptional({ enum: PartitionType, default: PartitionType.NONE })
  @IsOptional()
  @IsEnum(PartitionType)
  partitionType?: PartitionType;

  @ApiPropertyOptional({ default: 10 })
  @IsOptional()
  @IsInt()
  @Min(1) @Max(100)
  numRounds?: number;

  @ApiPropertyOptional({ default: 5 })
  @IsOptional()
  @IsInt()
  @Min(1) @Max(50)
  localEpochs?: number;

  @ApiPropertyOptional({ default: 0.01 })
  @IsOptional()
  @IsNumber()
  @Min(0.0001) @Max(1)
  learningRate?: number;

  @ApiPropertyOptional({ default: 32 })
  @IsOptional()
  @IsInt()
  @Min(8) @Max(256)
  batchSize?: number;

  @ApiPropertyOptional({ default: 42 })
  @IsOptional()
  @IsInt()
  @Min(0) @Max(999999)
  randomSeed?: number;

  @ApiPropertyOptional({ default: 0.2 })
  @IsOptional()
  @IsNumber()
  @Min(0.05) @Max(0.5)
  testSize?: number;

  @ApiPropertyOptional({ default: false })
  @IsOptional()
  @IsBoolean()
  differentialPrivacy?: boolean;

  @ApiPropertyOptional({
    default: false,
    description: 'Up-weight the minority (diabetes) class during training',
  })
  @IsOptional()
  @IsBoolean()
  balanceClasses?: boolean;

  @ApiPropertyOptional({ default: false, description: 'Select FedAvg configuration by development CV and refit before final test scoring' })
  @IsOptional()
  @IsBoolean()
  optimizeModel?: boolean;

  @ApiPropertyOptional({ default: 0, description: 'FedProx proximal strength. 0 keeps plain FedAvg; above 0 trains with FedProx' })
  @IsOptional()
  @IsNumber()
  @Min(0) @Max(10)
  proximalMu?: number;

  @ApiPropertyOptional({ enum: ['logistic', 'mlp'], default: 'logistic', description: 'Shared model: logistic regression or a one-hidden-layer network' })
  @IsOptional()
  @IsIn(['logistic', 'mlp'])
  modelFamily?: 'logistic' | 'mlp';

  @ApiPropertyOptional({ default: 16, description: 'Hidden units of the federated network' })
  @IsOptional()
  @IsInt()
  @Min(2) @Max(64)
  hiddenUnits?: number;

  @ApiPropertyOptional({ default: 0.5, description: 'Dirichlet concentration for Non-IID partitions; smaller means stronger label skew' })
  @IsOptional()
  @IsNumber()
  @Min(0.01) @Max(100)
  dirichletAlpha?: number;

  @ApiPropertyOptional({ default: false, description: 'Choose the decision cutoff on validation records after training' })
  @IsOptional()
  @IsBoolean()
  tuneThreshold?: boolean;

  @ApiPropertyOptional({ type: () => DpConfigDto })
  @IsOptional()
  @ValidateNested()
  @Type(() => DpConfigDto)
  dpConfig?: DpConfigDto;
}
