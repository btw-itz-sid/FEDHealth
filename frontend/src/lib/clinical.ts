import type { FeatureField } from './pima';
export interface ClinicalField extends FeatureField { options?: string[]; numeric?: boolean }
export const CLINICAL_FEATURE_FIELDS: ClinicalField[] = [
  { name: 'age', label: 'Age', min: .01, max: 120, step: .01, unit: 'years', description: 'Age at measurement' },
  { name: 'gender', label: 'Recorded gender', min: 0, max: 0, step: 1, unit: '', description: 'Category recorded in the source schema', options: ['Female', 'Male', 'Other'], numeric: false },
  { name: 'hypertension', label: 'Hypertension history', min: 0, max: 1, step: 1, unit: '', description: 'Recorded history: 0 = no, 1 = yes', options: ['0', '1'] },
  { name: 'heart_disease', label: 'Heart disease history', min: 0, max: 1, step: 1, unit: '', description: 'Recorded history: 0 = no, 1 = yes', options: ['0', '1'] },
  { name: 'smoking_history', label: 'Smoking history', min: 0, max: 0, step: 1, unit: '', description: 'Use No Info when the history is not recorded', options: ['No Info', 'never', 'former', 'current', 'not current', 'ever'], numeric: false },
  { name: 'bmi', label: 'BMI', min: 10, max: 100, step: .1, unit: 'kg/m²', description: 'Body mass index' },
  { name: 'HbA1c_level', label: 'HbA1c', min: 2, max: 20, step: .1, unit: '%', description: 'Contemporaneous laboratory measurement' },
  { name: 'blood_glucose_level', label: 'Blood glucose', min: 20, max: 500, step: 1, unit: 'mg/dL', description: 'Measurement as recorded in the dataset schema. Collection timing is not verified.' },
];
export const CLINICAL_SAMPLES: Record<string, Record<string, number | string>> = {
  'Fictional example A': { gender: 'Female', age: 35, hypertension: 0, heart_disease: 0, smoking_history: 'never', bmi: 24, HbA1c_level: 5, blood_glucose_level: 110 },
  'Fictional example B': { gender: 'Male', age: 62, hypertension: 1, heart_disease: 0, smoking_history: 'former', bmi: 33, HbA1c_level: 8, blood_glucose_level: 240 },
};
