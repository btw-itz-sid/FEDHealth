import { IsIn, IsNumber, IsOptional, IsString, Max, Min } from 'class-validator';

export class ClinicalPredictionDto {
  @IsIn(['Female', 'Male', 'Other']) gender: string;
  @IsNumber() @Min(.01) @Max(120) age: number;
  @IsIn([0, 1]) hypertension: number;
  @IsIn([0, 1]) heart_disease: number;
  @IsIn(['No Info', 'never', 'former', 'current', 'not current', 'ever']) smoking_history: string;
  @IsNumber() @Min(10) @Max(100) bmi: number;
  @IsNumber() @Min(2) @Max(20) HbA1c_level: number;
  @IsNumber() @Min(20) @Max(500) blood_glucose_level: number;
  @IsOptional() @IsString() modelId?: string;
}
