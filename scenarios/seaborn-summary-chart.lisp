;;; A headless chart; NIL error-bars means disabled, not Python False.
(in-package #:py4cl3-scenarios)

(defscenario "seaborn-summary-chart"
  :summary "Turn a dataframe into a statistical chart without plotting boilerplate."
  :requires ("pandas" "pyarrow" "seaborn" "matplotlib")
  :fixtures ("sales.parquet" "chart.png")
  :run
  (let* ((sales (pd:read-parquet (fixture-path "sales.parquet")))
         (chart (sns:barplot sales :x :category :y :amount
                           :estimator :sum :error-bars nil :backend :agg)))
    (sns:save chart (fixture-path "chart.png")))
  :checks
  ((:path ("observations" "bar_labels") :op "equal" :value #("books" "tech"))
   (:path ("observations" "bar_heights") :op "near" :value #(30d0 5d0) :tolerance 1d-10)
   (:path ("observations" "png_signature") :op "equal" :value "89504e470d0a1a0a")
   (:path ("observations" "plot_closed") :op "equal" :value t)))
