;;; ASDF entrypoints for the existing source-based runtime.
(asdf:defsystem "py4cl3"
  :description "Use Python libraries from interactive Common Lisp programs"
  :author "jcguu95 <jcguu95@gmail.com>"
  :maintainer "jcguu95 <jcguu95@gmail.com>"
  :license "MIT"
  :homepage "https://github.com/jcguu95/py4cl3"
  :bug-tracker "https://github.com/jcguu95/py4cl3/issues"
  :source-control (:git "https://github.com/jcguu95/py4cl3.git")
  :components ((:module "common-lisp"
                :components ((:file "asdf-loader")
                             (:static-file "frontends.lisp")
                             (:static-file "py4cl3.lisp")
                             (:static-file "py4c.lisp")
                             (:static-file "embedded-native.lisp"))))
  :in-order-to ((asdf:test-op (asdf:test-op "py4cl3/tests"))))

(asdf:defsystem "py4cl3/tests"
  :description "Explicit regression and application tests for py4cl3"
  :author "jcguu95 <jcguu95@gmail.com>"
  :license "MIT"
  :depends-on ("py4cl3")
  :components ((:module "common-lisp"
                :components ((:file "asdf-test-loader")
                             (:static-file "run-tests.lisp"))))
  :perform (asdf:test-op (operation system)
             (declare (ignore operation system))
             (uiop:symbol-call :py4cl3.tests :run-all)))
