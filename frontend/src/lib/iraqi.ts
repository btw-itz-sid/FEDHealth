import type { ClinicalField } from './clinical';
export const IRAQI_FEATURE_FIELDS: ClinicalField[] = [
  {name:'Gender',label:'Recorded gender',min:0,max:0,step:1,unit:'',description:'Dataset category',options:['F','M'],numeric:false},
  {name:'AGE',label:'Age',min:.01,max:120,step:.1,unit:'years',description:'Age as recorded'},
  {name:'Urea',label:'Urea',min:0,max:1000,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'Cr',label:'Creatinine',min:0,max:10000,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'HbA1c',label:'HbA1c',min:0,max:100,step:.01,unit:'',description:'Contemporaneous dataset measurement'},
  {name:'Chol',label:'Cholesterol',min:0,max:100,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'TG',label:'Triglycerides',min:0,max:1000,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'HDL',label:'HDL',min:0,max:100,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'LDL',label:'LDL',min:0,max:1000,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'VLDL',label:'VLDL',min:0,max:1000,step:.01,unit:'',description:'Dataset numeric measurement'},
  {name:'BMI',label:'BMI',min:0,max:200,step:.01,unit:'',description:'Dataset numeric measurement'},
];
export const IRAQI_SAMPLES: Record<string,Record<string,string|number>>={
  'Fictional Iraqi example A':{Gender:'F',AGE:45,Urea:5,Cr:70,HbA1c:5.2,Chol:4.5,TG:1.2,HDL:1.4,LDL:2.4,VLDL:.6,BMI:26},
  'Fictional Iraqi example B':{Gender:'M',AGE:60,Urea:8,Cr:95,HbA1c:8.1,Chol:6.1,TG:2.5,HDL:1.1,LDL:3.8,VLDL:1.2,BMI:32},
};
