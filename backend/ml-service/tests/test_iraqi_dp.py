"""Mechanism arithmetic tests, not extra dataset/noise configurations."""
import sys
from pathlib import Path
import numpy as np
import pytest

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT/'tmp/torch-research-deps'),str(ROOT/'backend/ml-service/research')]
torch=pytest.importorskip('torch')
pytest.importorskip('opacus')
from opacus import GradSampleModule
from opacus.optimizers import DPOptimizer
from opacus.accountants import RDPAccountant
from run_iraqi_dp import fixed_encoder,model,vector,set_vector,NOISE

def test_per_example_clipping_arithmetic():
    raw=torch.nn.Linear(2,1,bias=False)
    with torch.no_grad():raw.weight.zero_()
    net=GradSampleModule(raw)
    opt=DPOptimizer(torch.optim.SGD(net.parameters(),lr=1.),noise_multiplier=0.,max_grad_norm=1.,expected_batch_size=2)
    loss=torch.nn.functional.binary_cross_entropy_with_logits(net(torch.tensor([[3.,0.],[0.,4.]])).flatten(),torch.tensor([0.,1.]))
    loss.backward();opt.step()
    # Individual gradients [1.5,0], [0,-2] -> [1,0], [0,-1], then /2.
    np.testing.assert_allclose(raw.weight.detach().numpy(),[[-.5,.5]],atol=1e-6)

def test_accountant_rounds_persist_and_composition():
    a=RDPAccountant()
    for _ in range(14):a.step(noise_multiplier=1.2,sample_rate=1/7)
    e1=a.get_epsilon(1e-5);state=a.state_dict()
    b=RDPAccountant();b.load_state_dict(state)
    for _ in range(14):b.step(noise_multiplier=1.2,sample_rate=1/7)
    assert b.get_epsilon(1e-5)>e1
    combined=RDPAccountant();combined.history=a.history+b.history
    assert combined.get_epsilon(1e-5)>b.get_epsilon(1e-5)

def test_encoder_is_fixed_and_architecture_order_roundtrip():
    e=fixed_encoder();assert e.knots_.shape==(5,10)
    assert not hasattr(e,'scaler')
    m=model();v=vector(m);assert len(v)==6081
    other=model();set_vector(other,v)
    np.testing.assert_array_equal(vector(other),v)
    assert NOISE==(.8,1.2,2.)
