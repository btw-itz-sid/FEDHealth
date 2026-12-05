/* Frozen public fold-0 development encoder. No patient records or checkpoint scores. */
export const IRAQI_RESEARCH_PROTOCOL = {
  "id": "iraqi-research-mlp-fedavg-v2",
  "featureProfile": "iraqi-clinical-v1",
  "features": [
    "Gender",
    "AGE",
    "Urea",
    "Cr",
    "HbA1c",
    "Chol",
    "TG",
    "HDL",
    "LDL",
    "VLDL",
    "BMI"
  ],
  "target": "CLASS",
  "positiveLabel": "Y",
  "negativeLabels": [
    "N",
    "P"
  ],
  "excludedColumns": [
    "ID",
    "No_Pation"
  ],
  "encoder": "iraqi_fold0_dev_reference_hinges_v1",
  "centers": [
    0.568039950062422,
    53.54307116104869,
    5.1133121098626715,
    69.60049937578027,
    8.308189762796504,
    4.894007490636704,
    2.3870536828963798,
    1.1929088639200998,
    2.670212234706617,
    1.8998751560549312,
    29.604182272159797
  ],
  "scales": [
    0.495348932769117,
    8.537408615841079,
    3.0907841834847622,
    64.87294948806637,
    2.4934450582721475,
    1.3035968851202435,
    1.4197059913894357,
    0.6474267920930773,
    1.1379165225905825,
    3.767210193709666,
    4.929094860271851
  ],
  "hingeKnots": [
    [
      42.0,
      2.7,
      38.0,
      5.0,
      3.5,
      1.0,
      0.75,
      1.3,
      0.5,
      23.0
    ],
    [
      51.0,
      3.6,
      48.0,
      6.5,
      4.1,
      1.5,
      0.9,
      1.9,
      0.7,
      26.0
    ],
    [
      55.0,
      4.5,
      60.0,
      8.0,
      4.8,
      2.03,
      1.1,
      2.5,
      0.9,
      30.0
    ],
    [
      59.0,
      5.7,
      72.0,
      10.2,
      5.6,
      3.0,
      1.3,
      3.3,
      1.5,
      33.0
    ],
    [
      61.0,
      7.5,
      88.0,
      11.6,
      6.5,
      4.3,
      1.7,
      4.1,
      2.0,
      36.6
    ]
  ],
  "architecture": [
    61,
    64,
    32,
    1
  ],
  "activation": "relu",
  "optimizer": "adam",
  "learningRate": 0.003,
  "batchSize": 32,
  "localEpochs": 2,
  "rounds": 13,
  "seed": 20261205,
  "classWeights": {
    "negative": 1.5,
    "positive": 1
  },
  "weightDecay": 0.0001,
  "clipNorm": 5,
  "decisionThreshold": 0.5,
  "parameterCount": 6081,
  "parameterLayout": [
    "W1[64x61],b1[64]",
    "W2[32x64],b2[32]",
    "W3[1x32],b3[1]"
  ],
  "testFraction": 0.2,
  "validationFraction": 0.2,
  "encoderProvenance": {
    "source": "iraqi-bounded-v1 fold-0 development-only reference",
    "sourceEncoderSha256": "d383690e131a436f4bc5886ca3379fba995b41a8064d301b6afa661ce996bfcb",
    "evaluationRestriction": "Public reference encoder; only frozen fold-0 outer-test groups are independent of its fit. New hospital data require independent validation."
  },
  "initialization": "xorshift32_xavier_uniform_row_major_v1",
  "optimizerState": "reset_at_each_client_round"
} as const;
