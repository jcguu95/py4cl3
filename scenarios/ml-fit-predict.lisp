;;; Fit/predict is a thin CL frontend over scikit-learn.
(in-package #:py4cl3-scenarios)

(defscenario "ml-fit-predict"
  :summary "Fit an existing Python classifier through a small native CL API."
  :requires ("scikit-learn")
  :fixtures ()
  :run
  (let ((model (ml:make-classifier :random-forest :random-state 0)))
    (ml:fit model #2A((0 0) (0 1) (1 0) (1 1)) #(0 0 1 1))
    (ml:to-array (ml:predict model #2A((1 1)))))
  :checks
  ((:path ("result") :op "equal" :value #(1))
   (:path ("observations" "model_instances") :op "equal" :value 1)
   (:path ("observations" "fit_calls") :op "equal" :value 1)
   (:path ("observations" "predict_calls") :op "equal" :value 1)
   (:path ("observations" "labels_are_cl_array") :op "equal" :value t)))
