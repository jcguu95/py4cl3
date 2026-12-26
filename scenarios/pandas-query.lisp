;;; PD:QUERY is a proposed macro; SUM/ROW-COUNT below are its DSL operators.
(in-package #:py4cl3-scenarios)

(defscenario "pandas-query"
  :summary "Express a reusable, vectorized dataframe query in CL."
  :requires ("pandas" "pyarrow")
  :fixtures ("sales.parquet")
  :run
  (let ((sales (pd:read-parquet (fixture-path "sales.parquet"))))
    (pd:to-records
      (pd:query sales
        (:where (> :amount 0))
        (:group-by :category)
        (:summarize (:revenue (sum :amount))
                    (:orders (row-count)))
        (:order-by :revenue :descending)
        (:limit 10))))
  :checks
  ((:path ("result") :op "equal"
    :value ((:category "books" :revenue 30 :orders 2)
            (:category "tech" :revenue 5 :orders 1)))
   (:path ("observations" "source_unchanged") :op "equal" :value t)
   (:path ("observations" "row_callbacks") :op "equal" :value 0)
   (:path ("observations" "records_are_cl_plists") :op "equal" :value t)))
