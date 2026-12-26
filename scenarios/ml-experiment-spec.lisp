;;; Batch size is the number of independent experiments, not training minibatches.
(in-package #:py4cl3-scenarios)

(defscenario "ml-experiment-spec"
  :summary "One reusable CL specification expands into six recorded experiments."
  :requires ("scikit-learn" "pandas" "pyarrow")
  :fixtures ("classification.parquet")
  :run
  (progn
    (ml:defexperiment classifier-comparison
      (:data :features '("x1" "x2") :target "label")
      (:models :logistic-regression :random-forest)
      (:seeds 0 1 2)
      (:split :stratified :test-size 0.25d0)
      (:metrics :f1 :roc-auc)
      (:schedule :jobs-per-batch 4))
    (ml:run-experiment 'classifier-comparison
                       :data (fixture-path "classification.parquet")))
  :checks
  ((:path ("result" "runs") :op "length-range" :minimum 6 :maximum 6)
   (:path ("result" "runs") :op "all-finite-range" :field "f1" :minimum 0 :maximum 1)
   (:path ("result" "runs") :op "all-finite-range" :field "roc_auc" :minimum 0 :maximum 1)
   (:path ("observations" "model_seed_pairs") :op "set-equal"
    :value #(#("logistic-regression" 0) #("logistic-regression" 1) #("logistic-regression" 2)
             #("random-forest" 0) #("random-forest" 1) #("random-forest" 2)))
   (:path ("observations" "max_active_jobs") :op "at-most" :value 4)
   (:path ("observations" "batch_sizes") :op "equal" :value #(4 2))
   (:path ("observations" "report_is_native_cl_object") :op "equal" :value t)))
