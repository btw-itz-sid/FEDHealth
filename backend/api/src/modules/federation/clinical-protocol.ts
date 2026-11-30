export const CLINICAL_FEATURES = ['gender', 'age', 'hypertension', 'heart_disease', 'smoking_history', 'bmi', 'HbA1c_level', 'blood_glucose_level'];
const numeric = ['age', 'hypertension', 'heart_disease', 'bmi', 'HbA1c_level', 'blood_glucose_level'];
const categories = { gender: ['Female', 'Male', 'Other'], smoking_history: ['No Info', 'never', 'former', 'current', 'not current', 'ever'] };
export const CLINICAL_PROTOCOL = {
  id: 'clinical-poly-logreg-v1', features: CLINICAL_FEATURES,
  parameterNames: [...numeric, ...Object.entries(categories).flatMap(([name, values]) => values.map(value => `${name}=${value}`)), 'HbA1c_squared', 'glucose_squared', 'HbA1c_x_glucose', 'bias'],
  numericFeatures: numeric, centers: [40, 0, 0, 28, 5.5, 150], scales: [30, 1, 1, 15, 2, 100], categories,
  encoder: 'fixed_clinical_polynomial_v1', localEpochs: 5, learningRate: .05, batchSize: 256,
  seed: 42, testFraction: .2, validationFraction: .2, balanceClasses: false, clipNorm: 5,
  l2Penalty: .0001, decisionThreshold: .35,
};
