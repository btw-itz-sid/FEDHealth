export const IRAQI_PROTOCOL = {
  id: 'iraqi-mlp-fedavg-v1', featureProfile: 'iraqi-clinical-v1',
  features: ['Gender','AGE','Urea','Cr','HbA1c','Chol','TG','HDL','LDL','VLDL','BMI'],
  target: 'CLASS', positiveLabel: 'Y', negativeLabels: ['N','P'], excludedColumns: ['ID','No_Pation'],
  encoder: 'fixed_iraqi_coordinates_v1', centers: [.5,50,10,70,7,5,2,1.5,3,1,27], scales: [.5,30,20,100,5,3,3,1.5,4,2,15],
  architecture: [11,32,16,1], activation: 'relu', optimizer: 'adam', learningRate: .001,
  batchSize: 32, localEpochs: 2, rounds: 30, seed: 20261205, classWeights: { negative: 1.5, positive: 1 },
  clipNorm: 5, decisionThreshold: .5, parameterCount: 929,
  parameterLayout: ['W1[32x11],b1[32]','W2[16x32],b2[16]','W3[1x16],b3[1]'],
  testFraction: .2, validationFraction: .2,
} as const;

export function initializeIraqiParameters(protocol: { seed: number; architecture: readonly number[] } = IRAQI_PROTOCOL): number[] {
  let state = protocol.seed >>> 0;
  const random = () => { state ^= state << 13; state ^= state >>> 17; state ^= state << 5; state >>>= 0; return state / 4294967296; };
  const params: number[] = [];
  const dims = protocol.architecture;
  for (let layer=0;layer<dims.length-1;layer++) {
    const input=dims[layer],output=dims[layer+1],limit=Math.sqrt(6/(input+output));
    for (let i=0;i<input*output;i++) params.push((2*random()-1)*limit);
    for (let i=0;i<output;i++) params.push(0);
  }
  return params;
}
