;;; WEB owns GUI-thread/event-loop integration. The domain object stays in CL.
(in-package #:py4cl3-scenarios)

(defscenario "qt-cl-state"
  :summary "Refresh one Qt WebEngine view after redefining a CL rendering method."
  :requires ("PySide6" "gui-capable-runtime")
  :fixtures ()
  :run
  (progn
    (defclass review-job ()
      ((phase :initarg :phase :accessor job-phase)))
    (defmethod render-job ((job review-job))
      (format nil "<h1>~A</h1>" (job-phase job)))
    (let ((job (make-instance 'review-job :phase :running)))
      (web:with-view (view :title "Current CL state")
        (web:html view (render-job job))
        (web:flush view)
        (defmethod render-job ((job review-job))
          (format nil "<h1>~A</h1>"
                  (string-downcase (symbol-name (job-phase job)))))
        (setf (job-phase job) :done)
        (web:html view (render-job job))
        (web:flush view)
        (render-job job))))
  :checks
  ((:path ("result") :op "equal" :value "<h1>done</h1>")
   (:path ("observations" "rendered_html") :op "equal" :value "<h1>done</h1>")
   (:path ("observations" "same_cl_object") :op "equal" :value t)
   (:path ("observations" "views_created") :op "equal" :value 1)
   (:path ("observations" "gui_thread_violations") :op "equal" :value 0)))
