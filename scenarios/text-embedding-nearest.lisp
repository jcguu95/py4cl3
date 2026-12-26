;;; A pre-provisioned local model is required. The query matches document 1 exactly.
(in-package #:py4cl3-scenarios)

(defscenario "text-embedding-nearest"
  :summary "Keep an encoder and document text embeddings, returning only small matches."
  :requires ("sentence-transformers" "authorized-local-text-embedding-model")
  :fixtures ("text-embedding-model")
  :run
  (let* ((encoder (text-embedding:load-model (fixture-path "text-embedding-model")
                                :local-files-only t))
         (documents (text-embedding:encode encoder
                      '("Common Lisp supports live development."
                        "Python has many useful libraries."))))
    (text-embedding:nearest encoder "Python has many useful libraries."
                 documents :limit 1))
  :checks
  ((:path ("result" 0 "index") :op "equal" :value 1)
   (:path ("result" 0 "score") :op "finite-range" :minimum -1 :maximum 1)
   (:path ("result") :op "length-range" :minimum 1 :maximum 1)
   (:path ("observations" "model_loads") :op "equal" :value 1)
   (:path ("observations" "implicit_text_embedding_copies") :op "equal" :value 0)
   (:path ("observations" "network_downloads") :op "equal" :value 0)
   (:path ("observations" "matches_are_native_records") :op "equal" :value t)))
