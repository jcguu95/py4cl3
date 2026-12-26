;;; The two-page PDF fixture contains "Page one" and "Page two".
(in-package #:py4cl3-scenarios)

(defscenario "pdf-page-text"
  :summary "Read a PDF page with scoped document lifetime."
  :requires ("pymupdf")
  :fixtures ("two-pages.pdf")
  :run
  (pdf:with-document (document (fixture-path "two-pages.pdf"))
    (pdf:page-text document 1 :trim t))
  :checks
  ((:path ("result") :op "equal" :value "Page two")
   (:path ("observations" "document_closed") :op "equal" :value t)
   (:path ("observations" "live_page_handles") :op "equal" :value 0)))
