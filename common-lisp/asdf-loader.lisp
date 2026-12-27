;;; The runtime currently loads its sources relative to *LOAD-TRUENAME*.
;;; Keep that loader intact and resolve it from ASDF's source directory,
;;; independently of the compiled loader's location or the current directory.
#-sbcl (error "py4cl3 currently requires SBCL on Linux.")
#-linux (error "py4cl3 currently requires Linux.")
(load (asdf:system-relative-pathname "py4cl3" "common-lisp/frontends.lisp"))
