import { IsIn, IsNumber, IsString, Max, Min, MinLength } from 'class-validator';
export class IraqiPredictionDto {
  @IsIn(['F','M']) Gender: string;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(Number.MIN_VALUE) @Max(120) AGE: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(1000) Urea: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(10000) Cr: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(100) HbA1c: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(100) Chol: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(1000) TG: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(100) HDL: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(1000) LDL: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(1000) VLDL: number;
  @IsNumber({allowNaN:false,allowInfinity:false}) @Min(0) @Max(200) BMI: number;
  @IsString() @MinLength(1) modelId: string;
}
