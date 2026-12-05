"""Research-architecture network protocol; independent weights/evaluation from offline CV."""
import json
from pathlib import Path
from . import iraqi_profile as base

PROTOCOL = json.loads(Path(__file__).with_name('iraqi_research_protocol.json').read_text())
PARAMETER_COUNT = PROTOCOL['parameterCount']
FEATURES = base.FEATURES
TARGET = base.TARGET

def encoder():
    return base.IraqiEncoder(PROTOCOL['centers'], PROTOCOL['scales'], PROTOCOL['hingeKnots']).fit(None)

def initialize():
    return base.initialize(PROTOCOL['seed'], PROTOCOL)

def train_delta(theta, X, y, round_number, client_id):
    return base.train_delta(theta, X, y, round_number, client_id, PROTOCOL)

def positive_probability(theta, X):
    return base.positive_probability(theta, X, PROTOCOL)
