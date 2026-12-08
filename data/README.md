# Datasets — FedHealth diabetes research

## Selected neural profile: Iraqi Dataset of Diabetes

The selected `iraqi-research-mlp-fedavg-v2` model uses the 1,000-record
Dataset of Diabetes, published by Ahlam Rashid (2020), Mendeley Data v1,
[DOI 10.17632/wj9rwkp9c2.1](https://doi.org/10.17632/wj9rwkp9c2.1).
Keep the source CSV local at `Datasets/Dataset of Diabetes .csv`.

Its 11 predictors are `Gender`, `AGE`, `Urea`, `Cr`, `HbA1c`, `Chol`, `TG`,
`HDL`, `LDL`, `VLDL` and `BMI`. `ID` and `No_Pation` are excluded from prediction.
Normalize whitespace in `CLASS` and gender categories. Y is positive; N/P
mean not currently classified diabetic. Repeated patient identifiers and
identical profiles remain grouped during evaluation. Preserve valid records.

See the frozen [dataset and preprocessing methodology](../docs/publication/final-20261206/DATASET_AND_PREPROCESSING.md)
for provenance, grouping, encoder fitting and the HbA1c limitation. The current
HTTP checkpoint's evaluation scope is separate from five-fold procedure scores.
The source CSV and binary checkpoints are not redistributed in Git.

## Separate historical profile: Kaggle clinical cohort

The earlier large-cohort research profile uses the existing
[Kaggle Diabetes Prediction Dataset, iammustafatz, version 1](https://www.kaggle.com/datasets/iammustafatz/diabetes-prediction-dataset).
Keep the downloaded CSV at `data/kaggle_diabetes_prediction.csv`. Source metadata,
version and SHA-256 are recorded in `data/kaggle_diabetes_prediction.json`.

The original file contains 100,000 rows. The existing documented cleaning policy
produces 95,964 distinct, nonconflicting input-label rows: 8,391 diabetic and
87,573 non-diabetic. The clean research copy is
`tmp/research-clean-v2/clinical8.csv`; client partitions do not add new patients.

The eight ordered raw inputs are `gender`, `age`, `hypertension`, `heart_disease`,
`smoking_history`, `bmi`, `HbA1c_level`, `blood_glucose_level`; the target is
`diabetes` (0/1). This is a different input contract from PIMA. Contemporaneous
lab classification does not establish future-onset prediction. Original clinical
origin, label timing and patient/site identifiers are not independently verified.
Source hosting and file integrity do not themselves establish clinical validity.

No CSV is committed or redistributed here. Follow the source's actual license
terms; the recorded label is "Data files © Original Authors".

## Secondary: PIMA benchmark

## About
This project uses the **PIMA Indians Diabetes Database** for its initial research baseline.
The dataset is originally from the National Institute of Diabetes and Digestive and Kidney Diseases.

## How to Obtain

### PIMA source: Kaggle
1. Visit: https://www.kaggle.com/datasets/uciml/pima-indians-diabetes-database
2. Download `diabetes.csv`
3. Place it in this directory: `data/diabetes.csv`

UCI dataset 34 is a separate diabetes time-series dataset, not this PIMA CSV;
do not rename or substitute it into the PIMA feature contract.

## Expected Schema

| Column | Type | Description | Valid Range |
|--------|------|-------------|-------------|
| Pregnancies | int | Number of pregnancies | 0–20 |
| Glucose | int | Plasma glucose concentration (2h OGTT) | 0–300 mg/dL |
| BloodPressure | int | Diastolic blood pressure | 0–200 mm Hg |
| SkinThickness | int | Triceps skin fold thickness | 0–100 mm |
| Insulin | int | 2-Hour serum insulin | 0–1000 μU/mL |
| BMI | float | Body mass index | 0–80 kg/m² |
| DiabetesPedigreeFunction | float | Diabetes pedigree function | 0.0–3.0 |
| Age | int | Age in years | 0–120 |
| Outcome | int | Binary target (1 = diabetes, 0 = no diabetes) | 0 or 1 |

## Missing Values
In the PIMA dataset, zero (0) values in Glucose, BloodPressure, SkinThickness, Insulin, and BMI
typically represent missing measurements, not actual zeros. The ML service handles this by
replacing these zeros with NaN before imputation.

## License
The original dataset is publicly available for research and educational purposes.
Verify the license terms from the source before any non-educational use.

## Important
- Do NOT commit the CSV file to version control
- The `.gitignore` excludes `data/*.csv`
- This dataset is used for research and education, not clinical validation
