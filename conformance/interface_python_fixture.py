"""Ordinary test objects used through the public Python bridge. No bridge code."""
import gc
import threading
import weakref

_state = {'mutations': 0, 'calls': 0, 'repr_calls': 0,
          'callbacks': {}, 'weak': []}


def reset():
    _state.update(mutations=0, calls=0, repr_calls=0, callbacks={}, weak=[])


def scalar(value):
    return value


def type_name(value):
    return type(value).__name__


def bind(a, /, b=2, *, scale=1):
    _state['calls'] += 1
    return (a + b) * scale


def exact_kwargs(**kwargs):
    _state['calls'] += 1
    return sorted(kwargs.items())


def new_object():
    result = Box()
    _state['weak'].append(weakref.ref(result))
    return result


class Box:
    def __init__(self):
        self.answer = 42
        self.label = ''
        self.items = [10, 20, 30]

    def __getitem__(self, index):
        return self.items[index]

    def __setitem__(self, index, value):
        _state['mutations'] += 1
        self.items[index] = value

    @property
    def broken(self):
        raise ValueError('property marker')

    def total(self, *, scale=1):
        _state['calls'] += 1
        return sum(self.items) * scale

    def alias(self):
        return self

    def __repr__(self):
        _state['repr_calls'] += 1
        raise RuntimeError('foreign repr must not run')


def identity(a, b):
    return a is b


def container():
    return [False, None, [], [1, 2]]


def cyclic_container():
    result = []
    result.append(result)
    return result


def large_object(elements=1048576):
    # Its creation is intentional; bridge transfer on returning a proxy is not.
    return bytes(elements)


def raise_error():
    raise ValueError('python marker')


def call_callback(cb, value=21):
    return cb(value)


def retain_callback(cb, name='r'):
    _state['callbacks'][name] = cb
    return True


def invoke_retained(name='r', value=21):
    return _state['callbacks'][name](value)


def drop_retained(name='r'):
    _state['callbacks'].pop(name, None)


def foreign_thread_callback(cb):
    result, failures = [], []
    def run():
        try:
            result.append(cb(21))
        except BaseException as error:
            failures.append(error)
    worker = threading.Thread(target=run)
    worker.start()
    worker.join(timeout=5)
    if worker.is_alive():
        raise TimeoutError('callback thread did not finish')
    if failures:
        raise failures[0]
    return result[0]


def collect_and_count():
    gc.collect()
    return sum(ref() is not None for ref in _state['weak'])


def counter(name):
    return _state[name]


def fail_after_increment():
    _state['mutations'] += 1
    raise_error()


def dictionary():
    return {1: 'integer', '1': 'string', 'value': [False, None]}
