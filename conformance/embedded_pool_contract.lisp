(load (merge-pathnames "../common-lisp/py4cl3.lisp" *load-truename*))
(let* ((s (py:start-session :mode :embedded)) (py::*session* s)
       (np (py:import "numpy")) (sum (py:attr np "sum"))
       (a (make-array 131072 :element-type 'single-float :initial-element 2f0))
       (saved (symbol-function 'py::n-bytearray)))
 (assert (= 262144d0 (py:call sum a)))
 (unwind-protect
  (progn
   (setf (symbol-function 'py::n-bytearray)
         (lambda (&rest args) (declare (ignore args)) (error "Allocating a new owned bytearray instead of reusing a free buffer.")))
   (dotimes (i 20) (fill a (float i 1f0)) (assert (= (* i 131072) (py:call sum a)))))
  (setf (symbol-function 'py::n-bytearray) saved))
 (py:release sum) (py:release np) (py:close-session s))
(format t "PASS reuse-free-owned-buffer-with-updated-values~%")
