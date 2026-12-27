;;; Loading test entrypoints does not run tests, install packages or download assets.
(load (asdf:system-relative-pathname "py4cl3" "common-lisp/run-tests.lisp"))
