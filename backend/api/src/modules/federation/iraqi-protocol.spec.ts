import { aggregateRound } from './protocol';
import { IRAQI_PROTOCOL, initializeIraqiParameters } from './iraqi-protocol';
import { IRAQI_RESEARCH_PROTOCOL } from './iraqi-research-protocol';

describe('versioned Iraqi network MLP FedAvg',()=>{
  it('keeps the compact and frozen research architecture parameter schemas separate',()=>{
    expect(initializeIraqiParameters(IRAQI_PROTOCOL)).toHaveLength(929);
    const research=initializeIraqiParameters(IRAQI_RESEARCH_PROTOCOL);
    expect(research).toHaveLength(6081);
    expect(IRAQI_RESEARCH_PROTOCOL.hingeKnots).toHaveLength(5);
    expect(initializeIraqiParameters(IRAQI_RESEARCH_PROTOCOL)).toEqual(research);
    expect(IRAQI_RESEARCH_PROTOCOL).not.toHaveProperty('metrics');
  });
  it('has deterministic matching-shaped global weights and exact weighted aggregation',()=>{
    const initial=initializeIraqiParameters();
    expect(initial).toHaveLength(IRAQI_PROTOCOL.parameterCount);
    expect(initializeIraqiParameters()).toEqual(initial);
    const deltaA=Array(initial.length).fill(0);const deltaB=Array(initial.length).fill(0);
    deltaA[0]=.2;deltaB[0]=-.1;
    const session:any={parameters:initial,participants:[{hospitalId:'a',clientId:0},{hospitalId:'b',clientId:1}],
      updates:{a:{numSamples:20,delta:deltaA},b:{numSamples:80,delta:deltaB}},currentRound:1,config:IRAQI_PROTOCOL};
    const trace=aggregateRound(session).evalMetrics.federation_trace;
    expect(trace.parameter_count).toBe(IRAQI_PROTOCOL.parameterCount);
    expect(trace.weighted_delta[0]).toBeCloseTo(-.04,12);
    expect(trace.global_after[0]).toBeCloseTo(initial[0]-.04,12);
    expect(trace.parameter_order).toEqual(IRAQI_PROTOCOL.parameterLayout);
  });
});
