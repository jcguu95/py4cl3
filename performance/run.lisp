(require :asdf)
(defpackage :py4cl3.benchmarks (:use :cl) (:export :run-all :run-candidates :run-hostile :run-embedded-native))
(in-package :py4cl3.benchmarks)
(defparameter *root* (truename (merge-pathnames "../" (make-pathname :name nil :type nil :defaults *load-truename*))))
(defun run-all (&key output (python (or (uiop:getenv "PY4CL3_PYTHON") "python3"))
                      (lisp "sbcl") baseline-root dependency-root
                      (rounds 3) (samples 10) (small-n 1000)
                      (backends '(:socket :embedded :shm-sem :shm-spin :shm-hybrid
                                  :py4cl2 :py4cl2-cffi :py4cl2-cffi-gil)))
 (unless output (error "Choose a new output directory; existing attempts are never replayed."))
 (when (and (some (lambda (x) (search "PY4CL2" (symbol-name x))) backends)
            (not (and baseline-root dependency-root)))
  (error "Provide pinned baseline sources and installed CL dependencies with :baseline-root and :dependency-root. Nothing is installed automatically."))
 (let ((args (list python (namestring (merge-pathnames "performance/run.py" *root*))
                   "--sbcl" lisp "--python" python "--output" (namestring (pathname output))
                   "--rounds" (princ-to-string rounds) "--samples" (princ-to-string samples)
                   "--small-n" (princ-to-string small-n) "--backends")))
  (setf args (append args (mapcar (lambda (x) (string-downcase (symbol-name x))) backends)))
  (when baseline-root
   (setf args (append args (list "--baseline-root" (namestring (pathname baseline-root))))))
  (when dependency-root
   (setf args (append args (list "--dependency-root" (namestring (pathname dependency-root))))))
  (uiop:run-program args :directory *root* :output *standard-output* :error-output *error-output*)))
(defun run-candidates (&rest options)
 (apply #'run-all :backends '(:socket :embedded :shm-sem :shm-spin :shm-hybrid) options))
(defun run-hostile (&key (python (or (uiop:getenv "PY4CL3_PYTHON") "python3")))
 (uiop:run-program (list python "-m" "unittest" "-v" "conformance.test_performance_regressions")
  :directory *root* :output *standard-output* :error-output *error-output*))


(defun run-embedded-native (&key (python (or (uiop:getenv "PY4CL3_PYTHON") "python3")))
 (uiop:run-program (list python "-m" "unittest" "-v" "conformance.test_embedded_native")
  :directory *root* :output *standard-output* :error-output *error-output*))
