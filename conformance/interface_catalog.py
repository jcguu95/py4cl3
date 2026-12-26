"""Public CL forms are the executable source of truth for interface v1.

All common cases run unchanged in every profile. Backend-specific cases retain
explicit selectors. Expected values belong to the controller, never the driver.
"""
import math
from .catalog import Case
from .interface_contract import API, RULES, PROFILES, VERSION

profiles = PROFILES
cases = []
FIXTURE = 'conformance.interface_python_fixture'


class InterfaceCase(Case):
    def __init__(self, name, area, rules, *, modes=None, stress=False, setup=True):
        self.value = {'id': 'interface/' + area + '/' + name, 'area': area,
                      'rules': list(rules), 'modes': modes, 'stress': stress,
                      'requires': ['core', 'public-interface'],
                      'timeout_seconds': 600 if stress else 25, 'steps': [], 'checks': []}
        self.step('create_interface_harness', contract_version=VERSION,
                  package='py4cl3-interface-fixture', python_fixture=FIXTURE,
                  session_defaults={'shm_waiting': 'hybrid', 'live_requests': 64, 'dedup_records': 64,
                                    'copy_budget_bytes': 16777216, 'deadline_ms': 1000})
        if setup:
            self.eval('(progn (setf *s* (py:start-session :mode (mode) :waiting (waiting))) t)', True)
            self.eval('(py:using-session (*s*) (setf *f* (py:import "' + FIXTURE + '")) t)', True)
            self.eval('(py:using-session (*s*) (py:method *f* "reset"))', 'none', summary='python-none')

    def eval(self, form, expected, *, error=None, summary='json-value'):
        step = self.step('eval_cl', status='error' if error else 'ok', form=form, summary=summary)
        self.expect(step, error if error else expected, 'error_code' if error else 'value')
        return step

    def use(self, form, expected, **kwargs):
        return self.eval('(py:using-session (*s*) ' + form + ')', expected, **kwargs)

    def fault(self, name, **args):
        step = self.step('inject_interface_fault', name=name, **args)
        self.expect(step, name, 'exercised_fault')

    def observe(self, field, expected, *, operator='equal'):
        step = self.step('observe_interface', field=field)
        self.check(step, ['data', 'value'], expected, operator)

    def near(self, field, value, tolerance):
        self.observe(field, {'value': value, 'absolute_tolerance': tolerance}, operator='near')

    def finish(self):
        self.step('destroy_interface_harness', discard_unknown=False, terminate_only_owned_children=True)
        return self.value


def save(c):
    cases.append(c.finish())


def obj(c):
    c.use('(progn (setf *o* (py:method *f* "new_object")) t)', True)


# Session scopes: exact public forms, restoration on every kind of exit.
for exit_kind, body in (
        ('normal', '42'), ('throw', '(throw \'done 42)'),
        ('condition', '(error "body marker")')):
    c = InterfaceCase('using-' + exit_kind, 'session', ['S1', 'S2'])
    c.eval('(progn (setf *s2* (py:start-session :mode (mode) :waiting (waiting))) t)', True)
    if exit_kind == 'normal':
        form = '(py:using-session (*s*) (py:using-session (*s2*) 42) (py:method *f* "scalar" 42))'
    elif exit_kind == 'throw':
        form = '(py:using-session (*s*) (catch \'done (py:using-session (*s2*) ' + body + ')) (py:method *f* "scalar" 42))'
    else:
        form = '(py:using-session (*s*) (handler-case (py:using-session (*s2*) ' + body + ') (error () nil)) (py:method *f* "scalar" 42))'
    c.eval(form, 42)
    c.eval('(py:using-session (*s2*) (py:method (py:import "builtins") "len" #(1 2)))', 2)
    save(c)
for exit_kind in ('normal', 'throw', 'condition'):
    c = InterfaceCase('with-' + exit_kind, 'session', ['S3', 'S5'], setup=False)
    body = '(setf *escaped* (py:import "builtins")) '
    if exit_kind == 'normal':
        c.eval('(py:with-session (:mode (mode) :waiting (waiting)) ' + body + '42)', 42)
    elif exit_kind == 'throw':
        c.eval('(catch \'done (py:with-session (:mode (mode) :waiting (waiting)) ' + body + '(throw \'done 42)))', 42)
    else:
        c.eval('(handler-case (py:with-session (:mode (mode) :waiting (waiting)) ' + body + '(error "body marker")) (error (e) (princ-to-string e)))', 'body marker')
    c.eval('(py:method *escaped* "len" #(1))', None, error='py:closed-session')
    c.observe('live_sessions', 0)
    save(c)
c = InterfaceCase('no-implicit-start', 'session', ['S1'], setup=False)
c.eval('(py:import "math")', None, error='py:no-active-session')
c.observe('sessions_started', 0)
save(c)
c = InterfaceCase('unsupported-mode', 'session', ['S1', 'M2'], setup=False)
c.eval('(py:start-session :mode :not-a-backend)', None, error='py:unsupported-backend')
c.observe('sessions_started', 0)
save(c)
c = InterfaceCase('safe-close-idempotent', 'session', ['S5'])
c.eval('(progn (py:close-session *s*) (py:close-session *s*) t)', True)
c.eval('(py:using-session (*s*) (py:import "math"))', None, error='py:closed-session')
c.observe('double_closes', 0)
save(c)
for resource in ('proxy', 'array', 'callback', 'buffer'):
    c = InterfaceCase('foreign-' + resource, 'session', ['S4', 'A4'])
    c.step('create_foreign_resource', kind=resource, destination_variable='*foreign*')
    c.use('(py:method *f* "scalar" *foreign*)', None, error='py:wrong-session')
    c.observe('rejected_owner_invocations', 0)
    c.observe('implicit_copies', 0)
    save(c)
for failure in ('stale-generation', 'closed-origin', 'unknown-origin'):
    c = InterfaceCase(failure, 'session', ['S4', 'S5', 'E2'])
    obj(c)
    c.fault(failure, target='*o*', reconnect_replay=False)
    c.use('(py:attr *o* "answer")', None,
          error='py:unknown-outcome' if failure == 'unknown-origin' else 'py:closed-session')
    c.observe('handle_recreations', 0)
    c.observe('automatic_replays', 0)
    save(c)

c = InterfaceCase('module-cache-same-session', 'proxy', ['P1'])
c.use('(py:method *f* "identity" (py:import "math") (py:import "math"))', True)
c.use('(py:method (py:import "math") "comb" 100 2)', 4950)
c.observe('generated_package_wrappers', 0)
save(c)
for name in ('module-that-does-not-exist-4cl3', 'numpy;raise RuntimeError'):
    c = InterfaceCase('import-error-' + str(len(cases)), 'proxy', ['P1', 'E1'])
    c.use('(py:import "' + name + '")', None, error='py:python-error')
    c.observe('last_python_error_type', 'ModuleNotFoundError')
    c.use('(py:method *f* "scalar" 42)', 42)
    save(c)

# Calls and conversions use real ordinary Python functions in the fixture module.
for name, form, expected in (
        ('positional', '(py:method *f* "bind" 20 22)', 42),
        ('keyword', '(py:method *f* "bind" 20 :b 1 :scale 2)', 42),
        ('reordered', '(py:method *f* "bind" 20 :scale 2 :b 1)', 42),
        ('bound-attr', '(py:call (py:attr *f* "bind") 20 :b 22)', 42),
        ('call-star', '(py:call* (py:attr *f* "bind") :args \'(20) :kwargs \'(("b" . 1) ("scale" . 2)))', 42)):
    c = InterfaceCase(name, 'calls', ['C1', 'C2', 'C3'])
    c.use(form, expected)
    c.use('(py:method *f* "counter" "calls")', 1)
    save(c)
for name, form in (
        ('odd-keywords', '(py:method *f* "bind" 20 :scale)'),
        ('duplicate-keywords', '(py:method *f* "bind" 20 :b 1 :b 2)'),
        ('keyword-before-position', '(py:method *f* "bind" :scale 2 20)'),
        ('keyword-collision', '(py:method *f* "exact_kwargs" :some-name 1 :some_name 2)'),
        ('nonstring-name', '(py:call* (py:attr *f* "bind") :args \'(20) :kwargs \'((42 . 2)))'),
        ('duplicate-exact-name', '(py:call* (py:attr *f* "bind") :args \'(20) :kwargs \'(("b" . 1) ("b" . 2)))')):
    c = InterfaceCase(name, 'calls', ['C1', 'C2'])
    c.use(form, None, error='py:invalid-argument')
    c.use('(py:method *f* "counter" "calls")', 0)
    save(c)
for name, form in (
        ('positional-only', '(py:method *f* "bind" :a 20)'),
        ('missing-positional', '(py:method *f* "bind")'),
        ('unknown-keyword', '(py:method *f* "bind" 20 :missing 1)'),
        ('double-binding', '(py:method *f* "bind" 20 22 :b 1)')):
    c = InterfaceCase(name, 'calls', ['C3', 'E1'])
    c.use(form, None, error='py:python-error')
    c.observe('last_python_error_type', 'TypeError')
    c.use('(py:method *f* "counter" "calls")', 0)
    c.use('(py:method *f* "scalar" 42)', 42)
    save(c)
for name, form, expected in (
        ('canonical-keyword', '(py:to-cl (py:method *f* "exact_kwargs" :some-name 42))', [['some_name', 42]]),
        ('exact-case-name', '(py:to-cl (py:call* (py:attr *f* "exact_kwargs") :args nil :kwargs \'(("some_Name" . 42))))', [['some_Name', 42]])):
    c = InterfaceCase(name, 'calls', ['C1', 'C2', 'V3'])
    c.use(form, expected)
    save(c)
for number in (0, -1, 2**53+1, 2**63, 2**127+19):
    c = InterfaceCase('integer-' + str(number), 'values', ['V1'])
    c.use('(py:method *f* "scalar" ' + str(number) + ')', number)
    save(c)
for name, form, expected in (
        ('true', 't', True), ('false', 'nil', False), ('none', 'py:none', 'none'),
        ('unicode', '"繁體中文🙂é"', '繁體中文🙂é'),
        ('nul', '(coerce (list #\\a (code-char 0) #\\b) \'string)', 'a\0b')):
    c = InterfaceCase(name, 'values', ['V1'])
    c.use('(py:method *f* "scalar" ' + form + ')', expected,
          summary='python-none' if name == 'none' else 'json-value')
    c.use('(py:method *f* "type_name" ' + form + ')',
          'bool' if name in ('true', 'false') else 'NoneType' if name == 'none' else 'str')
    save(c)
for name, expression, expected in (
        ('list', "'(1 2)", 'list'), ('vector', '#(1 2)', 'list'),
        ('empty-list', '(py:list)', 'list'), ('tuple', '(py:tuple 1 2)', 'tuple'),
        ('empty-tuple', '(py:tuple)', 'tuple'),
        ('bytes', "(make-array 3 :element-type '(unsigned-byte 8) :initial-contents '(0 128 255))", 'bytes')):
    c = InterfaceCase(name, 'values', ['V2'])
    c.use('(py:method *f* "type_name" ' + expression + ')', expected)
    c.use('(py:method (py:import "builtins") "len" ' + expression + ')', 0 if name.startswith('empty') else 3 if name == 'bytes' else 2)
    save(c)
for name, expression in (('symbol', "'unmapped-symbol"), ('keyword-data', "(py:call* (py:attr *f* \"scalar\") :args '(:unmapped))"),
                         ('cyclic-list', '(let ((x (list 1))) (setf (cdr x) x) (py:method *f* "scalar" x))')):
    c = InterfaceCase(name, 'values', ['V2'])
    c.use(expression if name != 'symbol' else '(py:method *f* "scalar" ' + expression + ')', None, error='py:invalid-argument')
    c.observe('partial_argument_transfers', 0)
    save(c)
for name, expression, expected in (
        ('negative-zero', '(float-sign (py:method *f* "scalar" -0.0d0))', -1.0),
        ('double', '(py:method *f* "scalar" 1.25d0)', 1.25)):
    c = InterfaceCase(name, 'values', ['V1'])
    c.use(expression, expected)
    c.observe('float_precision_loss', 0)
    save(c)

for literal in ('#.(error "must remain data")', "__import__('os').system('must remain data')"):
    c = InterfaceCase('literal-' + str(len(cases)), 'values', ['V1'])
    quoted = '"' + literal.replace('\\', '\\\\').replace('"', '\\"') + '"'
    c.use('(py:method *f* "scalar" ' + quoted + ')', literal)
    c.observe('string_evaluation_side_effects', 0)
    save(c)

# Python object operations: identity, mutation, no hidden materialization.
for name, expression, expected in (
        ('get-attr', '(py:attr *o* "answer")', 42),
        ('set-attr', '(setf (py:attr *o* "label") "繁體")', '繁體'),
        ('negative-index', '(py:item *o* -1)', 30),
        ('slice', '(py:to-cl (py:item *o* (py:slice py:none py:none 2)))', [10, 30]),
        ('set-index', '(setf (py:item *o* 1) 99)', 99),
        ('method', '(py:method *o* "total" :scale 2)', 120),
        ('alias', '(py:method *f* "identity" *o* (py:method *o* "alias"))', True)):
    c = InterfaceCase(name, 'proxy', ['P1', 'P2'])
    obj(c)
    c.use(expression, expected)
    if name == 'set-attr':
        c.use('(py:attr *o* "label")', '繁體')
    if name == 'set-index':
        c.use('(py:item *o* 1)', 99)
        c.use('(py:method *f* "counter" "mutations")', 1)
    save(c)
for name, expression, error_type in (
        ('missing-attr', '(py:attr *o* "missing")', 'AttributeError'),
        ('property-error', '(py:attr *o* "broken")', 'ValueError'),
        ('index-error', '(py:item *o* 99)', 'IndexError'),
        ('invalid-slice', '(py:item *o* (py:slice py:none py:none 0))', 'ValueError')):
    c = InterfaceCase(name, 'proxy', ['P1', 'E1'])
    obj(c)
    c.use(expression, None, error='py:python-error')
    c.observe('last_python_error_type', error_type)
    c.use('(py:attr *o* "answer")', 42)
    save(c)
c = InterfaceCase('bounded-print-no-repr', 'proxy', ['P3'])
obj(c)
c.eval('(progn (setf *printed* (princ-to-string *o*)) t)', True)
c.eval('(<= (length *printed*) 256)', True)
c.use('(py:method *f* "counter" "repr_calls")', 0)
c.observe('printing_remote_calls', 0)
save(c)
c = InterfaceCase('large-return-stays-owner-side', 'proxy', ['P3', 'V3'])
c.use('(progn (setf *o* (py:method *f* "large_object" 8388608)) t)', True)
c.observe('bulk_bytes_received', 0)
c.use('(py:method (py:import "builtins") "len" *o*)', 8388608)
c.observe('bulk_bytes_received', 0)
save(c)
c = InterfaceCase('release-one-alias', 'proxy', ['P4'])
obj(c)
c.use('(progn (setf *alias* (py:method *o* "alias")) (py:release *o*) (py:release *o*) t)', True)
c.use('(py:attr *o* "answer")', None, error='py:released-handle')
c.use('(py:attr *alias* "answer")', 42)
c.use('(progn (py:release *alias*) t)', True)
c.use('(py:method *f* "collect_and_count")', 0)
save(c)
c = InterfaceCase('explicit-copy-distinguishes-empty-none-false', 'proxy', ['V1', 'V3'])
c.use('(let ((x (py:to-cl (py:method *f* "container")))) (vector (vectorp x) (eq (aref x 0) nil) (eq (aref x 1) py:none) (vectorp (aref x 2)) (length (aref x 2)) (aref (aref x 3) 1)))', [True, True, True, True, 0, 2])
save(c)
c = InterfaceCase('cyclic-copy-explicit-error', 'proxy', ['V3'])
c.use('(py:to-cl (py:method *f* "cyclic_container"))', None, error='py:invalid-argument')
c.observe('unbounded_copy_allocations', 0)
c.use('(py:method *f* "scalar" 42)', 42)
save(c)
c = InterfaceCase('copy-budget-before-bulk', 'proxy', ['V3'])
c.fault('lower-copy-budget', bytes=1024)
c.use('(progn (setf *o* (py:method *f* "large_object" 1048576)) t)', True)
c.use('(py:to-cl *o*)', None, error='py:invalid-argument')
c.observe('bulk_bytes_received', 0)
save(c)

c = InterfaceCase('dictionary-keys-and-explicit-copy', 'proxy', ['P1', 'P2', 'V3'])
c.use('(progn (setf *o* (py:method *f* "dictionary")) (vector (py:item *o* 1) (py:item *o* "1")))', ['integer', 'string'])
c.use('(let ((x (py:to-cl *o*))) (vector (hash-table-p x) (gethash 1 x) (gethash "1" x) (eq (aref (gethash "value" x) 1) py:none)))', [True, 'integer', 'string', True])
save(c)
c = InterfaceCase('iterator-exception-preserves-session', 'proxy', ['P1', 'E1'])
c.use('(progn (setf *it* (py:method (py:import "builtins") "iter" #(42))) (py:method (py:import "builtins") "next" *it*))', 42)
c.use('(py:method (py:import "builtins") "next" *it*)', None, error='py:python-error')
c.observe('last_python_error_type', 'StopIteration')
c.use('(py:method *f* "scalar" 42)', 42)
save(c)
c = InterfaceCase('complex-scalar', 'values', ['V1'])
c.use('(let ((x (py:method *f* "scalar" #c(1d0 2d0)))) (vector (realpart x) (imagpart x)))', [1.0, 2.0])
save(c)
for name, keyword in (('unicode-name', '繁體'), ('empty-string-name', '')):
    c = InterfaceCase(name, 'calls', ['C2'])
    c.use('(py:to-cl (py:call* (py:attr *f* "exact_kwargs") :args nil :kwargs \'(("' + keyword + '" . 42))))', [[keyword, 42]])
    save(c)

# Arrays: public copy/shared access, shape/layout and actual owner data.
for dtype in ('int8', 'uint8', 'int16', 'uint16', 'int32', 'uint32', 'int64', 'uint64', 'float32', 'float64'):
    c = InterfaceCase('copy-' + dtype, 'array', ['A1', 'A3', 'V3'])
    c.use('(progn (setf *a* (py:array #2A((1 2) (3 4)) :dtype :' + dtype + ' :copy t)) t)', True)
    c.use('(py:to-cl (py:attr *a* "shape"))', [2, 2])
    c.use('(py:item *a* (py:tuple 1 0))', 3.0 if dtype.startswith('float') else 3)
    c.observe('array_dtype', dtype)
    c.observe('array_explicit_copies', 1)
    save(c)
c = InterfaceCase('copy-is-independent', 'array', ['A1', 'A4'])
c.eval('(progn (setf *source* (make-array 3 :element-type \'double-float :initial-contents \'(1d0 2d0 3d0))) t)', True)
c.use('(progn (setf *a* (py:array *source* :dtype :float64 :copy t)) (setf (aref *source* 0) 99d0) (py:item *a* 0))', 1.0)
c.use('(progn (setf (py:item *a* 1) 88d0) (aref *source* 1))', 2.0)
save(c)
c = InterfaceCase('no-silent-zero-copy-fallback', 'array', ['A1'])
c.use('(py:array #(1 2 3) :dtype :int64 :copy nil)', None, error='py:copy-required')
c.observe('array_explicit_copies', 0)
save(c)
for shape in ('nil', "'(0 3)", "'(2 3)"):
    c = InterfaceCase('buffer-shape-' + shape, 'array', ['A2', 'A3'])
    c.use('(progn (setf *b* (py:make-buffer :shape ' + shape + ' :dtype :float64)) (setf *a* (py:array-view *b*)) t)', True)
    c.use('(py:to-cl (py:attr *a* "shape"))', [] if shape == 'nil' else [0, 3] if '0 3' in shape else [2, 3])
    c.observe('array_explicit_copies', 0)
    save(c)
c = InterfaceCase('stable-buffer-mutation-both-directions', 'array', ['A2', 'A3', 'A4'])
c.use('(progn (setf *b* (py:make-buffer :shape \'(2 3) :dtype :float64)) (setf *a* (py:array-view *b*)) (setf (py:buffer-ref *b* 1 2) 42d0) (py:item *a* (py:tuple 1 2)))', 42.0)
c.use('(progn (setf (py:item *a* (py:tuple 0 1)) 7d0) (py:buffer-ref *b* 0 1))', 7.0)
c.use('(let ((d (py:describe-storage *a*))) (vector (getf d :dtype) (getf d :shape) (getf d :strides) (getf d :owner) (getf d :shared-p) (getf d :writable-p)))', ['float64', [2, 3], [24, 8], 'cl-buffer', True, True], summary='storage-description')
c.observe('bulk_bytes_copied_after_initialization', 0)
save(c)
for name, expr, shape, contents in (
        ('transpose', '(py:attr *a* "T")', [3, 2], [[0, 3], [1, 4], [2, 5]]),
        ('reverse', '(py:item *a* (py:slice py:none py:none -1))', [2, 3], [[3, 4, 5], [0, 1, 2]])):
    c = InterfaceCase(name, 'array', ['A3', 'A4', 'V3'])
    c.use('(progn (setf *a* (py:array #2A((0 1 2) (3 4 5)) :dtype :int64 :copy t)) t)', True)
    c.use('(progn (setf *view* ' + expr + ') t)', True)
    c.use('(py:to-cl (py:attr *view* "shape"))', shape)
    c.use('(py:to-cl *view*)', contents)
    save(c)
for fault in ('negative-shape', 'overflow-shape', 'stale-mapping', 'readonly-write', 'resize-exported', 'release-active-view'):
    c = InterfaceCase(fault, 'array', ['A3', 'A4'])
    c.use('(progn (setf *b* (py:make-buffer :shape \'(2 3) :dtype :float64)) (setf *a* (py:array-view *b*)) t)', True)
    c.fault(fault, target='*b*', view='*a*')
    c.observe('invalid_memory_accesses', 0)
    c.observe('premature_unmaps', 0)
    c.observe('silent_array_copies', 0)
    c.observe('fault_rejected_or_safely_deferred', True)
    save(c)

c = InterfaceCase('view-survives-buffer-release', 'array', ['A2', 'A4', 'P4'])
c.use('(progn (setf *b* (py:make-buffer :shape \'(2) :dtype :float64)) (setf *a* (py:array-view *b*)) (setf (py:buffer-ref *b* 0) 42d0) (py:release *b*) (py:item *a* 0))', 42.0)
c.observe('premature_unmaps', 0)
save(c)
c = InterfaceCase('readonly-public-operation', 'array', ['A3'])
c.use('(progn (setf *a* (py:array #(1 2) :dtype :int64 :copy t)) (py:method *a* "setflags" :write nil) t)', True)
c.use('(getf (py:describe-storage *a*) :writable-p)', False)
c.use('(setf (py:item *a* 0) 99)', None, error='py:python-error')
c.use('(py:item *a* 0)', 1)
c.observe('last_python_error_type', 'ValueError')
save(c)
for name, form in (
        ('negative-shape-public', '(py:make-buffer :shape \'(-1 3) :dtype :float64)'),
        ('overflow-shape-public', '(py:make-buffer :shape \'(18446744073709551616 3) :dtype :float64)'),
        ('int8-overflow', '(py:array #(128) :dtype :int8 :copy t)'),
        ('uint64-negative', '(py:array #(-1) :dtype :uint64 :copy t)'),
        ('integer-fraction', '(py:array #(1.5d0) :dtype :int64 :copy t)')):
    c = InterfaceCase(name, 'array', ['A1', 'A3'])
    c.use(form, None, error='py:invalid-argument')
    c.observe('invalid_memory_accesses', 0)
    c.observe('partial_array_copies', 0)
    save(c)

for dtype, contents, form, expected in (
        ('float32', '#(1.25f0)', "(typep (py:item *a* 0) 'single-float)", True),
        ('float64', '#(1.25d0)', "(typep (py:item *a* 0) 'double-float)", True),
        ('bool', '#(t nil)', '(vector (py:item *a* 0) (py:item *a* 1))', [True, False]),
        ('complex64', '#(#c(1.0f0 2.0f0))', '(let ((x (py:item *a* 0))) (vector (realpart x) (imagpart x) (typep (realpart x) \'single-float)))', [1.0, 2.0, True]),
        ('complex128', '#(#c(1d0 2d0))', '(let ((x (py:item *a* 0))) (vector (realpart x) (imagpart x) (typep (realpart x) \'double-float)))', [1.0, 2.0, True])):
    c = InterfaceCase('scalar-dtype-' + dtype, 'array', ['A1', 'V1'])
    c.use('(progn (setf *a* (py:array ' + contents + ' :dtype :' + dtype + ' :copy t)) t)', True)
    c.use(form, expected)
    save(c)

# Callbacks: ownership/thread tests use exact callbacks, not an opaque marker.
for name, method in (('normal', 'call_callback'), ('foreign-thread', 'foreign_thread_callback')):
    c = InterfaceCase(name, 'callback', ['B1', 'B3'])
    c.use('(py:method *f* "' + method + '" (py:callback (lambda (x) (* 2 x)) :lifetime :call))', 42)
    c.observe('callback_wrong_thread_calls', 0)
    c.observe('expired_callback_roots', 0)
    save(c)
c = InterfaceCase('nested-reentry', 'callback', ['B1', 'B3'])
c.use('(py:method *f* "call_callback" (py:callback (lambda (x) (py:method *f* "scalar" (* 2 x))) :lifetime :call))', 42)
c.observe('callback_deadlocks', 0)
save(c)
c = InterfaceCase('retained-survives-gc', 'callback', ['B2'])
c.use('(progn (setf *cb* (py:callback (lambda (x) (* 2 x)) :lifetime :retained)) (py:method *f* "retain_callback" *cb*))', True)
c.eval('(progn (full-gc) t)', True)
c.use('(py:method *f* "invoke_retained")', 42)
c.use('(progn (py:release *cb*) (py:release *cb*) t)', True)
c.use('(py:method *f* "invoke_retained")', None, error='py:python-error')
c.observe('expired_callback_executions', 0)
save(c)
c = InterfaceCase('call-scoped-retention-expires', 'callback', ['B1'])
c.use('(py:method *f* "retain_callback" (py:callback (lambda (x) (* 2 x)) :lifetime :call))', True)
c.use('(py:method *f* "invoke_retained")', None, error='py:python-error')
c.observe('expired_callback_executions', 0)
save(c)
c = InterfaceCase('release-during-invocation', 'callback', ['B2', 'P4'])
c.use('(progn (setf *cb* (py:callback (lambda (x) (py:release *cb*) (* 2 x)) :lifetime :retained)) (py:method *f* "call_callback" *cb*))', 42)
c.use('(py:method *f* "call_callback" *cb*)', None, error='py:released-handle')
c.observe('callback_premature_root_drops', 0)
save(c)
c = InterfaceCase('callback-condition-context', 'callback', ['E1', 'B3'])
c.use('(py:method *f* "call_callback" (py:callback (lambda (x) (declare (ignore x)) (error "CL callback marker")) :lifetime :call))', None, error='py:python-error')
c.observe('error_contains_cl_context', True)
c.observe('error_contains_python_context', True)
c.use('(py:method *f* "scalar" 42)', 42)
save(c)

c = InterfaceCase('retained-without-local-handle', 'callback', ['B2', 'S5'])
c.use('(let ((cb (py:callback (lambda (x) (* 2 x)) :lifetime :retained))) (py:method *f* "retain_callback" cb))', True)
c.eval('(progn (full-gc) t)', True)
c.use('(py:method *f* "invoke_retained")', 42)
c.eval('(progn (py:close-session *s*) t)', True)
c.observe('live_callback_roots', 0)
save(c)
c = InterfaceCase('gc-inside-callback', 'callback', ['B1', 'B3'])
c.use('(py:method *f* "call_callback" (py:callback (lambda (x) (full-gc) (* 2 x)) :lifetime :call))', 42)
c.observe('callback_premature_root_drops', 0)
save(c)
for name, form in (('invalid-function', '(py:callback "not a function" :lifetime :call)'),
                   ('invalid-lifetime', '(py:callback (lambda (x) x) :lifetime :not-a-lifetime)')):
    c = InterfaceCase(name, 'callback', ['B1', 'B2'])
    c.use(form, None, error='py:invalid-argument')
    c.observe('live_callback_roots', 0)
    save(c)

# Conditions: usable REPL and no unsafe replay as a generic recovery operation.
c = InterfaceCase('python-condition-accessors', 'error', ['E1'])
c.use('(handler-case (py:method *f* "raise_error") (py:python-error (e) (vector (py:error-type e) (py:error-message e) (and (search "raise_error" (py:error-traceback e)) t))))', ['ValueError', 'python marker', True])
c.use('(py:method *f* "scalar" 42)', 42)
save(c)
for fault in ('lost-reply', 'partial-read', 'blocked-write', 'interpreter-loss', 'unconfirmed-disconnect'):
    c = InterfaceCase(fault, 'error', ['E2', 'S5', 'M2'],
                      modes=['socket'] if fault == 'partial-read' else ['embedded'] if fault == 'interpreter-loss'
                      else ['socket', 'shm-sem', 'shm-spin', 'shm-hybrid'] if fault == 'unconfirmed-disconnect' else None)
    c.fault(fault, request='effectful', accept_before_loss=True)
    c.use('(py:method *f* "fail_after_increment")', None, error='py:unknown-outcome')
    c.observe('last_unknown_request_present', True)
    c.observe('last_condition_is_python_error', False)
    c.observe('automatic_replays', 0)
    c.observe('effect_count', 1)
    c.eval('(py:close-session *s*)', None, error='py:busy-session')
    c.observe('unknown_roots_retained', True)
    save(c)
c = InterfaceCase('unknown-request-accessor', 'error', ['E2'])
c.fault('lost-reply', request='effectful', accept_before_loss=True)
c.use('(handler-case (py:method *f* "fail_after_increment") (py:unknown-outcome (e) (and (py:unknown-request e) t)))', True)
c.observe('automatic_replays', 0)
save(c)
c = InterfaceCase('cleanup-preserves-original-condition', 'error', ['S3', 'E2'], setup=False)
c.fault('lost-reply-in-with-session', accept_before_loss=True)
c.eval('(handler-case (py:with-session (:mode (mode) :waiting (waiting)) (py:method (py:import "' + FIXTURE + '") "fail_after_increment")) (py:unknown-outcome (e) (and (py:unknown-request e) t)))', True)
c.observe('cleanup_masked_original_condition', False)
c.observe('automatic_replays', 0)
c.observe('unknown_roots_retained', True)
save(c)

# Physical modes: these supplement, never replace, common semantics.
for name, modes, fields in (
        ('socket-physical', ['socket'], {'socket_frames_positive': True, 'same_process': False, 'shm_payload_frames': 0}),
        ('embedded-physical', ['embedded'], {'same_process': True, 'socket_frames': 0, 'json_encodes': 0, 'gil_violations': 0}),
        ('shm-physical', ['shm-sem', 'shm-spin', 'shm-hybrid'], {'same_process': False, 'shm_payload_frames_positive': True,
                                                            'torn_reads': 0, 'guard_corruptions': 0})):
    c = InterfaceCase(name, 'mode', ['M1', 'M2'], modes=modes)
    c.use('(py:method *f* "scalar" 42)', 42)
    for field, expected in fields.items():
        c.observe(field, expected)
    c.observe('silent_backend_fallbacks', 0)
    save(c)
for name, modes in (
        ('fragmentation-backpressure-deadline', ['socket']),
        ('gil-contention-and-teardown', ['embedded']),
        ('lost-wakeup-wraparound', ['shm-sem', 'shm-spin', 'shm-hybrid'])):
    c = InterfaceCase(name, 'mode', ['M2', 'E2'], modes=modes)
    c.fault(name, deadline_ms=50, slots=2, queue_capacity=2)
    c.observe('wrong_results', 0)
    c.observe('silent_backend_fallbacks', 0)
    c.observe('automatic_replays', 0)
    c.observe('completion_or_error_ms', 50, operator='at-most')
    save(c)

# Real interface workflow: expected numerical values remain outside the driver.
for fault in ('none', 'gc-between-callbacks', 'two-sessions', 'callback-condition', 'unknown-reply'):
    c = InterfaceCase('ode-' + fault, 'workflow', ['W1', 'P3', 'B1', 'E1', 'E2'])
    c.use('(progn (setf *np* (py:import "numpy")) (setf *integrate* (py:import "scipy.integrate")) (setf *plt* (py:import "matplotlib.pyplot")) (py:method *plt* "switch_backend" "Agg") t)', True)
    c.use('(progn (setf *times* (py:method *np* "linspace" :start 0d0 :stop (* 2 pi) :num 20)) t)', True)
    if fault != 'none':
        c.fault(fault, target='odeint', recover_fresh_fixture=True, no_replay=True)
    ode_form = '(progn (setf *data* (py:method *integrate* "odeint" :func (py:callback (lambda (y time) (declare (ignore time)) (py:list (py:item y 1) (- (py:item y 0)))) :lifetime :call) :y0 (py:array #(1d0 0d0) :dtype :float64 :copy t) :t *times*)) t)'
    if fault in ('callback-condition', 'unknown-reply'):
        c.use(ode_form, None, error='py:python-error' if fault == 'callback-condition' else 'py:unknown-outcome')
        c.step('start_independent_workflow_fixture', retain_original_unknown=True, replay=False,
               public_forms=[s['args']['form'] for s in c.value['steps'] if s['op'] == 'eval_cl'
                             and ('*np*' in s['args']['form'] or '*times*' in s['args']['form'])])
    c.use(ode_form, True)
    c.use('(py:to-cl (py:attr *data* "shape"))', [20, 2])
    c.observe('bulk_bytes_received_before_explicit_copy', 0)
    c.use('(progn (py:method *plt* "plot" *data*) (py:method *plt* "xlabel" "Time") (py:method *plt* "savefig" (artifact-path "result.pdf")) t)', True)
    c.use('(py:to-cl *data*)', 'numeric-array', summary='numeric-array')
    values = [[math.cos(i*2*math.pi/19), -math.sin(i*2*math.pi/19)] for i in range(20)]
    c.near('ode_values', values, 5e-7)
    c.near('plot_y_values', [[x[0] for x in values], [x[1] for x in values]], 5e-7)
    c.observe('pdf_signature_hex', '25504446')
    c.observe('plot_xlabel', 'Time')
    c.observe('automatic_replays', 0)
    save(c)
for area, rules in (('session', ['S2', 'S4', 'S5']), ('proxy', ['P3', 'P4']),
                    ('array', ['A2', 'A4']), ('callback', ['B2', 'B3'])):
    c = InterfaceCase('bounded-million', area, rules, stress=True)
    c.step('run_public_interface_churn', iterations=1000000, public_forms={
        'scalar': '(py:method *f* "scalar" 42)',
        'object': '(py:method *f* "new_object")',
        'callback': '(py:callback (lambda (x) (* 2 x)) :lifetime :retained)',
        'buffer': '(py:make-buffer :shape \'(8 8) :dtype :float64)',
        'release': '(py:release *resource*)'}, area=area, seed=41,
        max_live=64, gc_every=31, fault_every=257, no_unknown_replay=True)
    c.observe('verified_operations', 1000000)
    c.observe('wrong_results', 0)
    c.observe('automatic_replays', 0)
    c.observe('peak_live_resources', 64, operator='at-most')
    c.observe('owned_bytes_growth_after_warmup', 16777216, operator='at-most')
    c.observe('resources_after_safe_drain', 0)
    save(c)


c = InterfaceCase('shm-default-hybrid', 'mode', ['S1', 'M1'], modes=['shm-hybrid'], setup=False)
c.eval('(progn (setf *s* (py:start-session :mode :shm)) t)', True)
c.observe('session_waiting', 'hybrid')
save(c)
for name, form in (('invalid-shm-wait', '(py:start-session :mode :shm :waiting :bad)'),
                   ('invalid-socket-wait', '(py:start-session :mode :socket :waiting :spin)')):
    c = InterfaceCase(name, 'session', ['S1'], setup=False)
    c.eval(form, None, error='py:invalid-argument')
    c.observe('sessions_started', 0)
    save(c)
