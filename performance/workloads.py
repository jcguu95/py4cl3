"""Common Python work for bridge comparisons. No installation or downloads."""
import os
import numpy as np

def add_one(x): return x + 1
def keyword_call(x, *, scale=2, offset=3): return x * scale + offset
def stringify(x): return str(x)
def receive_array(a, dtype): return float(np.asarray(a, dtype=dtype).sum(dtype=np.float64))
def make_array(n, dtype, strided=False):
    a = np.arange(n * (2 if strided else 1), dtype=dtype)
    return a[::2] if strided else a
def roundtrip_array(a, dtype): return np.array(a, dtype=dtype, copy=True)
def resident_array(n): return np.arange(n, dtype=np.float64)
def resident_step(a, x):
    a[0] = x
    return float(a[:100].sum())
def pandas_frame(n):
    import pandas as pd
    i = np.arange(n)
    return pd.DataFrame({'group': i % 10, 'value': i % 100})
def pandas_step(frame): return float(frame.groupby('group', sort=True)['value'].sum().sum())
def embedding_state():
    from sentence_transformers import SentenceTransformer
    model = SentenceTransformer(os.environ['PY4CL3_ASSET_TEXT_EMBEDDING_MODEL'],
                                device='cpu', local_files_only=True)
    vectors = model.encode(['Common Lisp interactive development', 'Python data libraries',
                            'a bridge between languages', 'a recipe for soup'],
                           normalize_embeddings=True)
    return model, vectors
def embedding_step(state):
    model, vectors = state
    q = model.encode(['interactive programming'], normalize_embeddings=True)
    return int(np.argmax((q @ vectors.T)[0]))

