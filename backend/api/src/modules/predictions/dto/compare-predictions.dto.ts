import { ArrayMaxSize, ArrayMinSize, ArrayUnique, IsArray, IsIn, IsObject, IsString, Matches } from 'class-validator';

export class ComparePredictionsDto {
  @IsIn(['pima-v1', 'clinical-demographic-v1', 'iraqi-clinical-v1'])
  inputProfile: 'pima-v1' | 'clinical-demographic-v1' | 'iraqi-clinical-v1';

  @IsArray() @ArrayMinSize(2) @ArrayMaxSize(4) @ArrayUnique()
  @IsString({ each: true }) @Matches(/^[A-Za-z0-9_-]{1,128}$/, { each: true })
  modelIds: string[];

  @IsObject()
  features: Record<string, string | number>;
}
