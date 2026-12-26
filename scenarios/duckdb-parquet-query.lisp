;;; Parameter binding avoids building SQL from fixture paths.
(in-package #:py4cl3-scenarios)

(defscenario "duckdb-parquet-query"
  :summary "Query a Parquet file with SQL and copy only the requested rows."
  :requires ("duckdb" "pyarrow")
  :fixtures ("sales.parquet")
  :run
  (db:with-connection (connection :duckdb :memory)
    (db:rows
      (db:query connection
        "SELECT category, SUM(amount) AS revenue FROM read_parquet(?) GROUP BY category ORDER BY category"
        :params (list (fixture-path "sales.parquet")))))
  :checks
  ((:path ("result") :op "equal" :value #(#("books" 30) #("tech" 5)))
   (:path ("observations" "parameters_bound") :op "equal" :value t)
   (:path ("observations" "connection_closed") :op "equal" :value t)))
