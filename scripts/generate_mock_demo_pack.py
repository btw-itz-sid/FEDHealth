"""Create reproducible synthetic fixtures. Reads no source data or model; makes no network calls."""
import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'backend/ml-service'))
from app.services.clinical_profile import FEATURES, validate_labeled
from app.services.dataset_service import validate_dataset
from app.services.evaluation_service import make_evaluation_split
from app.services.batch_evaluation_service import read_csv_bundle, parse_csv
from app.config import PIMA_FEATURE_COLUMNS

SCENARIOS = [
    ('01_balanced_quick', [160]*4, [.5]*4, .0, 'Quick balanced demo; equal hospital counts.'),
    ('02_negative_majority', [500]*4, [.1]*4, .0, '90% synthetic negative labels; explain the majority baseline.'),
    ('03_positive_majority', [240]*4, [.65]*4, .0, 'More synthetic positive labels; inspect recall and predicted-positive counts.'),
    ('04_unequal_hospital_sizes', [160,240,400,640], [.25,.35,.5,.65], .0, 'Different sample counts; show sample-weighted FedAvg.'),
    ('05_hospital_label_skew', [320]*4, [.1,.25,.55,.8], .0, 'Hospitals have different label proportions; explain non-identical populations.'),
    ('06_noisy_overlap', [320]*4, [.4]*4, .6, 'Feature distributions overlap strongly; show failures honestly.'),
]


def fake_frame(n, prevalence, rng, profile, overlap):
    y = np.array([1]*round(n*prevalence) + [0]*(n-round(n*prevalence)))
    rng.shuffle(y)
    # Arbitrary synthetic construction, unrelated to a fitted model or clinical thresholds.
    signal = y*(1-overlap) + .5*overlap
    age = np.round(np.clip(rng.normal(34+18*signal, 11, n), 21, 88), 2)
    if profile == 'clinical':
        frame = pd.DataFrame({
            'gender': rng.choice(['Female','Male','Other'], n, p=[.49,.49,.02]),
            'age': age, 'hypertension': rng.binomial(1,.08+.20*signal),
            'heart_disease': rng.binomial(1,.04+.12*signal),
            'smoking_history': rng.choice(['No Info','never','former','current','not current','ever'],n),
            'bmi': np.round(np.clip(rng.normal(25+6*signal,5,n),14,58),3),
            'HbA1c_level': np.round(np.clip(rng.normal(5.0+2.0*signal,.85+overlap,n),2.5,13),3),
            'blood_glucose_level': np.round(np.clip(rng.normal(104+84*signal,28+20*overlap,n),40,390),3),
            'diabetes': y,
        })
    else:
        frame = pd.DataFrame({
            'Pregnancies': rng.integers(0,10,n),
            'Glucose': np.round(np.clip(rng.normal(100+48*signal,23+15*overlap,n),45,260),3),
            'BloodPressure': np.round(np.clip(rng.normal(69+6*signal,10,n),38,120),3),
            'SkinThickness': np.round(np.clip(rng.normal(23+8*signal,7,n),5,65),3),
            'Insulin': np.round(np.clip(rng.normal(90+55*signal,38,n),8,360),3),
            'BMI': np.round(np.clip(rng.normal(26+7*signal,5,n),15,60),3),
            'DiabetesPedigreeFunction': np.round(np.clip(rng.gamma(2,.18,n)+.12*signal,.06,2.8),5),
            'Age': age, 'Outcome': y,
        })
    return frame


def csv_write(path, frame):
    path.parent.mkdir(parents=True,exist_ok=True)
    frame.to_csv(path,index=False,lineterminator='\n')
    assert path.stat().st_size < 5*1024*1024


def zip_write(path, files):
    path.parent.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for source in files:
            info=zipfile.ZipInfo(source.name,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            archive.writestr(info,source.read_bytes())
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
    read_csv_bundle(path.read_bytes(),path.name)


def main(output):
    output.mkdir(parents=True,exist_ok=True)
    manifest={'generator':'scripts/generate_mock_demo_pack.py','version':1,
              'provenance':'Entirely synthetic random fixtures; no Kaggle or patient records read. No model inspected or tuned.',
              'warning':'Functional demonstrations only; scores are not clinical accuracy or an external validation estimate.',
              'seed_rule':'Each scenario/profile/hospital uses its own documented NumPy seed.',
              'scenarios':[]}
    global_keys={'clinical':set(),'pima':set()}
    for scenario_index,(name,sizes,rates,overlap,description) in enumerate(SCENARIOS):
        entry={'scenario':name,'purpose':description,'profiles':{}}
        for profile_index,profile in enumerate(('clinical','pima')):
            folder=output/name/('clinical_saved_model' if profile=='clinical' else 'pima_training')
            frames=[];sources=[];hospitals=[]
            for hospital,(size,rate) in enumerate(zip(sizes,rates)):
                seed=20261130+scenario_index*100+profile_index*10+hospital
                frame=fake_frame(size,rate,np.random.default_rng(seed),profile,overlap)
                target='diabetes' if profile=='clinical' else 'Outcome'
                features=FEATURES if profile=='clinical' else PIMA_FEATURE_COLUMNS
                if profile=='clinical': validate_labeled(frame)
                else:
                    validation=validate_dataset(frame)
                    assert validation.is_valid,validation.errors
                # Every hospital supports the app's local stratified split.
                split=make_evaluation_split(frame[target].to_numpy(),.2,42)
                keys={tuple(row) for row in frame[features].itertuples(index=False,name=None)}
                assert len(keys)==len(frame) and not keys.intersection(global_keys[profile])
                global_keys[profile].update(keys)
                path=folder/'four_hospitals'/f'{name}_Hospital_{"ABCD"[hospital]}_MOCK.csv'
                csv_write(path,frame)
                sources.append(path);frames.append(frame)
                hospitals.append({'hospital':chr(65+hospital),'file':str(path.relative_to(output)),
                                  'rows':len(frame),'positive_labels':int(frame[target].sum()),'seed':seed,
                                  'split_seed_42':{'train':len(split.train),'validation':len(split.validation),'test':len(split.test)},
                                  'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
            combined=pd.concat(frames,ignore_index=True)
            csv_write(folder/f'{name}_combined_MOCK.csv',combined)
            # Combined represents exactly the union of the four groups, not additional data.
            zip_path=folder/f'{name}_four_hospitals_UPLOAD.zip'
            zip_write(zip_path,sources)
            feature_path=folder/f'{name}_features_only_MOCK.csv'
            csv_write(feature_path,combined.drop(columns=[target]))
            for _,body in read_csv_bundle(zip_path.read_bytes(),zip_path.name):
                parse_csv(body,features,target,profile=='clinical')
            entry['profiles'][profile]={'total_rows':len(combined),'positive_labels':int(combined[target].sum()),
                                        'hospital_files':hospitals,'combined_file':str((folder/f'{name}_combined_MOCK.csv').relative_to(output)),
                                        'upload_zip':str(zip_path.relative_to(output)),
                                        'features_only_file':str(feature_path.relative_to(output))}
        manifest['scenarios'].append(entry)
    bad=output/'validation_only_EXPECT_ERRORS'
    clinical=pd.read_csv(output/SCENARIOS[0][0]/'clinical_saved_model'/f'{SCENARIOS[0][0]}_combined_MOCK.csv').head(40)
    csv_write(bad/'INVALID_clinical_missing_bmi.csv',clinical.drop(columns=['bmi']))
    illegal=clinical.copy();illegal.loc[0,'gender']='Unsupported';csv_write(bad/'INVALID_clinical_category.csv',illegal)
    illegal=clinical.copy();illegal.loc[0,'diabetes']=2;csv_write(bad/'INVALID_clinical_target_2.csv',illegal)
    csv_write(bad/'INVALID_clinical_duplicate_rows.csv',pd.concat([clinical,clinical.iloc[:1]],ignore_index=True))
    pima=pd.read_csv(output/SCENARIOS[0][0]/'pima_training'/f'{SCENARIOS[0][0]}_combined_MOCK.csv').head(40)
    csv_write(bad/'INVALID_pima_missing_Outcome_TRAINING_ONLY.csv',pima.drop(columns=['Outcome']))
    illegal=pima.copy();illegal.loc[0,'Outcome']=2;csv_write(bad/'INVALID_pima_target_2.csv',illegal)
    (output/'MANIFEST.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    lines=['FEDHEALTH - SIX MOCK DEMO SCENARIOS','',
           'These are entirely synthetic fixtures, not real hospital/patient/Kaggle data.',
           'Generator uses fixed seeds and arbitrary feature/label relationships. It does not inspect any model.',
           'Do not present scores from these files as clinical or independent model accuracy.','',
           'A. TEST THE EXISTING SAVED MODEL (local new feature)',
           '1. Sign in as admin / assigned researcher. Open http://127.0.0.1:5173/batch-test.',
           '2. Check the active profile: clinical models need clinical_saved_model files; PIMA models need pima_training files.',
           '3. One CSV: choose a labeled *_combined_MOCK.csv and Run batch test.',
           '4. Grouped ZIP: choose *_four_hospitals_UPLOAD.zip for four per-file results + aggregate scores.',
           '5. A *_features_only_MOCK.csv returns predictions without accuracy/recall/F1, because labels are absent.',
           '6. Download the prediction CSV or full report. The active model/threshold stays unchanged.',
           'Uploads are processed centrally and not retained: this is NOT the local-private federated training workflow.','',
           'B. FRESH TRAINING - SPLIT MODE (PIMA simulation)',
           '1. Open Datasets; upload the scenario pima_training/*_combined_MOCK.csv.',
           '2. Wait for Ready for training. Open Training simulations > Federated hospital model.',
           '3. Select Split one dataset into simulated hospitals. Choose that dataset, four clients and a short demo schedule.',
           '4. This trains a NEW model on its training split; metrics use separate validation/test records.',
           '',
           'C. FRESH TRAINING - GROUP MODE (four separate PIMA CSVs)',
           '1. Extract the pima_training/*_four_hospitals_UPLOAD.zip, or browse pima_training/four_hospitals.',
           '2. Upload the four PIMA CSVs individually in Datasets (that page accepts CSV, not ZIP).',
           '3. Training simulations > Four separate hospital CSVs. Map A->A, B->B, C->C, D->D.',
           '4. These centrally uploaded CSVs are a simulation, not a privacy boundary demonstration.',
           '',
           'D. FOUR NETWORK CLIENTS (clinical profile)',
           'Use clinical_saved_model/four_hospitals files with four local client agents / launchers.',
           'Create a clinical-profile session; map each hospital key to its matching CSV; keep keys private.',
           'No CSV upload to the coordinator is needed in this independent-client workflow.',
           '',
           'DEMO ORDER']
    for name,sizes,rates,overlap,description in SCENARIOS:
        lines.append(f'{name}: {sum(sizes)} rows per profile. {description}')
    lines+=['','IMPORTANT',
            '- MASTER ZIP is a delivery bundle. Extract it; DO NOT upload the whole master archive.',
            '- Only filenames ending _UPLOAD.zip are direct batch-upload archives. They contain CSVs only.',
            '- Combined CSV == the union of its four hospital CSVs. Do not upload them together as five groups.',
            '- Different scenarios/profiles contain different synthetic records. Names/categories have no patient identifiers.',
            '- PIMA and clinical columns cannot be interchanged. Features-only files cannot be used for training.',
            '- validation_only_EXPECT_ERRORS contains intentional invalid examples. They should be rejected.',
            '- Batch testing does not train/split data. Split/group training creates new models.',
            '- Current changes are local until separately deployed. The public app may not have /batch-test yet.',
            '- No generated CSV or ZIP was uploaded by the generator.','',
            'CODES AND UNITS',
            'Clinical: age years; bmi kg/m2; HbA1c_level percent; blood_glucose_level mg/dL.',
            'Clinical gender: Female/Male/Other; smoking: No Info/never/former/current/not current/ever.',
            'hypertension, heart_disease and diabetes: 0 or 1.',
            'PIMA: Age years; Glucose mg/dL; BloodPressure mmHg; SkinThickness mm; Insulin microU/mL;',
            'BMI kg/m2; Pregnancies count; DiabetesPedigreeFunction synthetic score; Outcome 0/1.',
            'MANIFEST.json lists seeds, hashes, row counts and per-hospital train/validation/test sizes.']
    (output/'START_HERE.txt').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    # Two plainly named, CSV-only starters for the existing Training simulations UI.
    quick=output.parent/'training-simulation'
    quick.mkdir(parents=True,exist_ok=True)
    for scenario,destination in [('01_balanced_quick','01_PIMA_Training_Balanced_MOCK.csv'),
                                 ('06_noisy_overlap','02_PIMA_Training_Noisy_MOCK.csv')]:
        source=output/scenario/'pima_training'/f'{scenario}_combined_MOCK.csv'
        (quick/destination).write_bytes(source.read_bytes())
    (quick/'START_HERE.txt').write_text(
        'TRAINING SIMULATIONS - TWO SYNTHETIC PIMA STARTER FILES\n\n'
        '01_PIMA_Training_Balanced_MOCK.csv: 640 labeled rows, 320 positives.\n'
        '02_PIMA_Training_Noisy_MOCK.csv: 1280 labeled rows, 512 positives.\n\n'
        '1. Sign in as administrator or hospital-assigned researcher.\n'
        '2. Open Datasets. Choose one CSV and click Upload dataset. Wait for Ready for training.\n'
        '3. Open Training simulations and choose Federated hospital model.\n'
        '4. Select Split one dataset into simulated hospitals (the default four-file option needs FOUR CSVs).\n'
        '5. Select the uploaded validated dataset, give the experiment a name and click Start training.\n'
        '6. Repeat with the other CSV as a separate experiment. Inspect its validation/final-test results.\n\n'
        'Do not select these PIMA files for the clinical Hospital federation profile or clinical saved-model tests.\n'
        'These files are selected copies from the six-scenario mock pack, not additional independent records.\n'
        'Use them as separate demos. Scores are synthetic functional results, not clinical performance.\n'
        'No source data/model was read or tuned and no files were uploaded.\n',encoding='utf-8')
    # Fixed timestamps make the delivery bundle reproducible as well.
    master=output.parent/'FedHealth_6_Mock_Demo_Sets.zip'
    with zipfile.ZipFile(master,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(output.rglob('*')):
            if path.is_file():
                info=zipfile.ZipInfo(str(path.relative_to(output)).replace('\\','/'),date_time=(2026,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_DEFLATED
                archive.writestr(info,path.read_bytes())
    with zipfile.ZipFile(master) as archive:
        assert archive.testzip() is None
    print(json.dumps({'folder':str(output),'master_zip':str(master),'csv_files':len(list(output.rglob('*.csv'))),
                      'upload_zips':len(list(output.rglob('*_UPLOAD.zip'))),'master_bytes':master.stat().st_size,
                      'training_starters':str(quick),
                      'unique_synthetic_rows_per_profile':{k:len(v) for k,v in global_keys.items()},
                      'network_requests':0},indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'output/mock-demo-pack')
    main(parser.parse_args().output)
