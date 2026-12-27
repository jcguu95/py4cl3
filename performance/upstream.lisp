;;; Upstream-style workloads, with correctness checks and explicit materialization.
;;; Original sources remain unchanged in the explicitly supplied baseline tree.
(require :asdf)
(load (merge-pathnames "../common-lisp/py4cl3.lisp" *load-truename*))
(defvar *upstream-backend* (sb-ext:posix-getenv "PY4CL3_BENCH_BACKEND"))
(defvar *upstream-output* (sb-ext:posix-getenv "PY4CL3_BENCH_OUTPUT"))
(defvar *upstream-session* nil)
(defvar *upstream-worker-pid* nil)
(when (search "py4cl2" *upstream-backend*)
 (asdf:initialize-source-registry
  (list :source-registry
   (list :tree (pathname (sb-ext:posix-getenv "PY4CL3_BENCH_DEPENDENCIES")))
   (list :tree (pathname (sb-ext:posix-getenv "PY4CL3_BENCH_BASELINES")))
   :ignore-inherited-configuration))
 (if (equal *upstream-backend* "py4cl2")
  (progn (asdf:load-system "py4cl2") (push :upstream-py4cl2 *features*))
  (progn
   (asdf:load-system "py4cl2-cffi/config")
   (setf (symbol-value (find-symbol "*DISABLE-PYSTOP*" "PY4CL2-CFFI/CONFIG")) t)
   (asdf:load-system "py4cl2-cffi") (push :upstream-cffi *features*))))
(sb-alien:define-alien-routine ("clock_gettime" upstream-clock) sb-alien:int
 (clock sb-alien:int)
 (value (* (sb-alien:struct upstream-timespec (seconds sb-alien:long) (nanos sb-alien:long)))))
(defun upstream-now ()
 (sb-alien:with-alien ((value (sb-alien:struct upstream-timespec (seconds sb-alien:long) (nanos sb-alien:long))))
  (assert (zerop (upstream-clock 1 (sb-alien:addr value))))
  (+ (* (sb-alien:slot value 'seconds) 1000000000) (sb-alien:slot value 'nanos))))
(defun upstream-emit (&rest pairs)
 (with-open-file (s *upstream-output* :direction :output :if-exists :append :if-does-not-exist :create)
  (write-char #\{ s)
  (loop for (key value) on pairs by #'cddr for first = t then nil do
   (unless first (write-char #\, s))
   (py4c::json-write key s) (write-char #\: s)
   (if (floatp value) (format s "~,12F" value) (py4c::json-write value s)))
  (write-char #\} s) (terpri s)))
(defun upstream-invoke (fn &rest args)
 (cond
  #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2") (apply #'py4cl2:pycall fn args))
  #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*) (apply #'py4cl2-cffi:pycall fn args))
  (t (apply #'py:call fn args))))

(defun upstream-proc-metrics (pid)
 (if (null pid) (values 0d0 0)
  (with-open-file (stream (format nil "/proc/~D/stat" pid))
   (let* ((line (read-line stream))
          (fields (uiop:split-string (subseq line (+ 2 (position #\) line :from-end t))) :separator '(#\Space))))
    (values (/ (+ (parse-integer (nth 11 fields)) (parse-integer (nth 12 fields))) 100d0)
            (* 4096 (parse-integer (nth 21 fields))))))))

(defun upstream-measure-body (label n fn expected)
 (let ((worker-cpu (upstream-proc-metrics *upstream-worker-pid*)) (start (upstream-now)) (cpu (get-internal-run-time)) (last nil))
  (dotimes (i n)
   (setf last (funcall fn i))
   (assert (equalp last (funcall expected i))))
  (let ((wall (/ (- (upstream-now) start) 1000000000d0))
        (cpu-s (/ (- (get-internal-run-time) cpu) (float internal-time-units-per-second 1d0))))
   (upstream-emit "backend" *upstream-backend* "workload" label "status" "PASS"
    "operations" n "wall_s" wall "self_cpu_s" cpu-s
    "worker_cpu_s" (- (upstream-proc-metrics *upstream-worker-pid*) worker-cpu)
    "cpu_s" (+ cpu-s (- (upstream-proc-metrics *upstream-worker-pid*) worker-cpu))
    "rss_bytes" (+ (nth-value 1 (upstream-proc-metrics (sb-posix:getpid)))
                   (nth-value 1 (upstream-proc-metrics *upstream-worker-pid*)))
    "throughput" (/ n wall)
    "result" (princ-to-string last)))))
(defun upstream-measure (label n fn expected)
 (cond
  #+upstream-cffi ((equal *upstream-backend* "py4cl2-cffi-gil")
   (py4cl2-cffi::with-python-gil (upstream-measure-body label n fn expected)))
  (t (upstream-measure-body label n fn expected))))
(defun upstream-array-normal (add sum n)
 (let* ((a (make-array n :element-type 'single-float :initial-element 2f0))
        (intermediate (upstream-invoke add a a)))
  (cond
   ((search "py4cl2" *upstream-backend*) (upstream-invoke sum intermediate))
   (t
    (let* ((copied (py:to-cl intermediate)) (result (upstream-invoke sum copied)))
     (py:release intermediate) result)))))
(defun upstream-array-resident (add sum n)
 (let ((a (make-array n :element-type 'single-float :initial-element 2f0)))
  (cond
   #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2")
    (py4cl2:pyeval
     (py4cl2:with-remote-objects
      (upstream-invoke sum (upstream-invoke add a a)))))
   #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*)
    (py4cl2-cffi:with-remote-objects* (upstream-invoke sum (upstream-invoke add a a))))
   (t
    (let* ((intermediate (upstream-invoke add a a)) (result (upstream-invoke sum intermediate)))
     (py:release intermediate) result)))))
(defun upstream-main ()
 (cond
  #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2")
   (setf (py4cl2:config-var 'py4cl2:pycmd) (sb-ext:posix-getenv "PY4CL3_PYTHON"))
   (py4cl2:pystart) (py4cl2:pyexec "import numpy as np")
   (setf *upstream-worker-pid* (py4cl2:pyeval "__import__('os').getpid()")))
  #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*)
   (py4cl2-cffi:pystart :verbose nil) (py4cl2-cffi:pyexec "import numpy as np"))
  (t
   (setf *upstream-session* (apply #'py:start-session
    (cond ((equal *upstream-backend* "socket") '(:mode :socket))
     ((equal *upstream-backend* "embedded") '(:mode :embedded))
     ((equal *upstream-backend* "shm-sem") '(:mode :shm :waiting :semaphore))
     ((equal *upstream-backend* "shm-spin") '(:mode :shm :waiting :spin))
     ((equal *upstream-backend* "shm-hybrid") '(:mode :shm :waiting :hybrid)))))
   (setf py::*session* *upstream-session*)
   (unless (equal *upstream-backend* "embedded")
    (setf *upstream-worker-pid* (py::rpc "pid")))))
 (let* ((n (parse-integer (or (sb-ext:posix-getenv "PY4CL3_UPSTREAM_CALLS") "10000")))
        (array-n (parse-integer (or (sb-ext:posix-getenv "PY4CL3_UPSTREAM_ARRAY_N") "1000000")))
        (str nil) (add nil) (sum nil))
  (cond
   #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2")
    (setf str (compile nil '(lambda (i) (declare (optimize speed)) (py4cl2:pycall "str" i))))
    (setf add "np.add" sum "np.sum"))
   #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*)
    ;; Compile after PYSTART so the upstream compiler macro can resolve STR.
    (setf str (compile nil '(lambda (i) (declare (optimize speed)) (py4cl2-cffi:pycall "str" i))))
    (setf add "np.add" sum "np.sum"))
   (t
    (let ((callable (py:attr (py:import "builtins") "str")) (np (py:import "numpy")))
     (setf str (lambda (i) (py:call callable i)) add (py:attr np "add") sum (py:attr np "sum")))))
  (dotimes (i 100) (assert (string= (funcall str i) (princ-to-string i))))
  (upstream-measure "upstream/builtin-str" n str (lambda (i) (princ-to-string i)))
  #+upstream-cffi
  (when (search "py4cl2-cffi" *upstream-backend*)
   (upstream-emit "backend" *upstream-backend* "workload" "upstream/original-pystr"
    "status" "INVALID_SOURCE_SEMANTICS"
    "reason" "Original foreign-string-to-lisp receives PyObject*, not UTF-8 char*: not executed.")
   (let ((fn (compile nil '(lambda (i)
               (declare (optimize speed) (type (signed-byte 64) i))
               (py4cl2-cffi:with-pygc
                (cffi:foreign-string-to-lisp
                 (py4cl2-cffi::pyforeign-funcall "PyUnicode_AsUTF8"
                  :pointer (py4cl2-cffi::pyforeign-funcall "PyObject_Str"
                            :pointer (py4cl2-cffi:pythonize i) :pointer)
                  :pointer)))))))
    (upstream-measure "upstream/pystr-checked" n fn (lambda (i) (princ-to-string i)))))
  (dolist (variant '("normal" "resident"))
   (handler-case
    (upstream-measure (format nil "upstream/numpy-add-sum/~A/~D" variant array-n) 3
     (lambda (i) (declare (ignore i))
      (if (equal variant "normal") (upstream-array-normal add sum array-n)
          (upstream-array-resident add sum array-n)))
     (constantly (* array-n 4d0)))
    (serious-condition (e)
     (upstream-emit "backend" *upstream-backend*
      "workload" (format nil "upstream/numpy-add-sum/~A/~D" variant array-n)
      "status" (if (typep e 'py:unknown-outcome) "UNKNOWN" "ERROR") "error" (princ-to-string e))
     (when (typep e 'py:unknown-outcome) (error e)))))
  (cond
   #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2") (py4cl2:pystop))
   #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*) nil)
   (t (py:close-session *upstream-session*)))))
(handler-case (upstream-main)
 (serious-condition (e)
  (upstream-emit "backend" *upstream-backend* "workload" "upstream/session"
   "status" "ERROR" "error" (princ-to-string e))
  (sb-ext:exit :code 1)))

