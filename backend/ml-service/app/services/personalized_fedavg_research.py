"""Hospital-local fine-tuning of a compatible global FedAvg network.

No averaging of predictions or unrelated model architectures. These optional
personal weights remain local; they do not replace the global FedAvg weights.
"""
import numpy as np
from .weighted_deep_fedavg import weighted_local_adam_delta


def local_trajectory(global_parameters,x,y,*,hidden=(32,16),l2=.0001,
                     positive_weight=1.,learning_rate=.0003,epochs=5,seed=42):
    if not isinstance(epochs,int) or isinstance(epochs,bool) or not 1<=epochs<=10:
        raise ValueError('Expected 1-10 local epochs')
    current=np.asarray(global_parameters,float).copy()
    for epoch in range(1,epochs+1):
        delta,details=weighted_local_adam_delta(current,x,y,hidden=hidden,l2=l2,
            positive_weight=positive_weight,learning_rate=learning_rate,epochs=1,
            batch_size=256,seed=[seed,epoch,832],gradient_clip=5.,delta_clip=5.)
        current=current+delta
        yield epoch,current.copy(),dict(**details,epoch=epoch)
