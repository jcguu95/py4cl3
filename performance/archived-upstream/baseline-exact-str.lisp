(load "receipts/performance-sources/upstream-definitions.lisp")
(unless (member *upstream-backend* '("py4cl2" "py4cl2-cffi" "py4cl2-cffi-gil") :test #'equal)
 (error "Only completed, non-UNKNOWN baseline systems are permitted by this runner"))
(cond
 #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2")
  (setf (py4cl2:config-var 'py4cl2:pycmd) (sb-ext:posix-getenv "PY4CL3_PYTHON"))
  (py4cl2:pystart)
  (setf *upstream-worker-pid* (py4cl2:pyeval "__import__('os').getpid()")))
 #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*) (py4cl2-cffi:pystart :verbose nil)))
(defun exact-str-body (label n fn)
 (dolist (i '(0 1 99 10000)) (assert (string= (funcall fn i) (princ-to-string i))))
 (let ((worker-before (upstream-proc-metrics *upstream-worker-pid*))
       (cpu-before (get-internal-run-time)) (start (upstream-now)))
  (dotimes (i n) (funcall fn i))
  (let* ((wall (/ (- (upstream-now) start) 1000000000d0))
         (cpu (/ (- (get-internal-run-time) cpu-before) (float internal-time-units-per-second 1d0)))
         (worker (- (upstream-proc-metrics *upstream-worker-pid*) worker-before)))
   (assert (string= (funcall fn (1- n)) (princ-to-string (1- n))))
   (upstream-emit "backend" *upstream-backend* "workload" label "status" "PASS" "operations" n
    "wall_s" wall "self_cpu_s" cpu "worker_cpu_s" worker "cpu_s" (+ cpu worker)
    "throughput" (/ n wall) "timed_body" "dotimes: funcall only; verification outside timing"))))
(defun exact-str (label n fn)
 (cond
  #+upstream-cffi ((equal *upstream-backend* "py4cl2-cffi-gil")
   (py4cl2-cffi::with-python-gil (exact-str-body label n fn)))
  (t (exact-str-body label n fn))))
(let* ((n (if (search "py4cl2-cffi" *upstream-backend*) 1000000 10000))
       (fn (cond
         #+upstream-py4cl2 ((equal *upstream-backend* "py4cl2")
          (compile nil '(lambda (i) (declare (optimize speed)) (py4cl2:pycall "str" i))))
         #+upstream-cffi ((search "py4cl2-cffi" *upstream-backend*)
          (compile nil '(lambda (i) (declare (optimize speed)) (py4cl2-cffi:pycall "str" i)))))))
 (exact-str "upstream-exact/builtin-str" n fn))
#+upstream-cffi
(when (search "py4cl2-cffi" *upstream-backend*)
 (let ((fn (compile nil '(lambda (i)
             (declare (optimize speed) (type (signed-byte 64) i))
             (py4cl2-cffi:with-pygc
              (cffi:foreign-string-to-lisp
               (py4cl2-cffi::pyforeign-funcall "PyUnicode_AsUTF8"
                :pointer (py4cl2-cffi::pyforeign-funcall "PyObject_Str"
                          :pointer (py4cl2-cffi:pythonize i) :pointer)
                :pointer)))))))
  (exact-str "upstream-exact/pystr-corrected" 1000000 fn)))
#+upstream-py4cl2
(when (equal *upstream-backend* "py4cl2") (py4cl2:pystop))
