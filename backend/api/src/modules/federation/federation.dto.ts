import { ArrayMaxSize, ArrayMinSize, ArrayUnique, IsArray, IsIn, IsInt, IsNumber, IsOptional, IsString, IsUUID, Max, MaxLength, Min, MinLength } from 'class-validator';
import { Transform } from 'class-transformer';

export class CreateFederationDto {
  @Transform(({ value }) => typeof value === 'string' ? value.trim() : value)
  @IsString() @MinLength(2) @MaxLength(160) name: string;
  @IsArray() @ArrayMinSize(4) @ArrayMaxSize(4) @ArrayUnique() @IsUUID('all', { each: true }) hospitalIds: string[];
  @IsInt() @Min(1) @Max(50) numRounds: number;
  @IsOptional() @IsIn(['pima-logreg-fixed-v1', 'clinical-poly-logreg-v1', 'iraqi-mlp-fedavg-v1', 'iraqi-research-mlp-fedavg-v2']) protocolId?: string;
}
export class SubmitUpdateDto {
  @IsInt() @Min(1) @Max(50) round: number;
  @IsString() @MinLength(64) @MaxLength(64) baseModelHash: string;
  @IsInt() @Min(20) @Max(1000000) numSamples: number;
  @IsArray() @ArrayMinSize(9) @ArrayMaxSize(7000) @IsNumber({ allowNaN: false, allowInfinity: false }, { each: true }) delta: number[];
}
export class SubmitEvaluationDto {
  @IsInt() @Min(1) @Max(1000000) testCount: number;
  // Flattened [TN, FP, FN, TP] avoids nested-array validation gaps.
  @IsArray() @ArrayMinSize(4) @ArrayMaxSize(4) @IsInt({ each: true }) @Min(0, { each: true }) @Max(1000000, { each: true }) counts: number[];
}
