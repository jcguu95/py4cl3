;;; Reviewable syntax test; requires the proposed NP frontend.
(in-package #:py4cl3-scenarios)

(defscenario "numpy-linear-solve"
  :summary "Solve a linear system and explicitly copy the small result to CL."
  :requires ("numpy")
  :fixtures ()
  :run
  (np:to-array
    (np:solve #2A((3d0 1d0) (1d0 2d0)) #(9d0 8d0)))
  :checks
  ((:path ("result") :op "near" :value #(2d0 3d0) :tolerance 1d-12)
   (:path ("observations" "result_is_cl_array") :op "equal" :value t)
   (:path ("observations" "implicit_result_copies") :op "equal" :value 0)))
