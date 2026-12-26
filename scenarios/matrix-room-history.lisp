;;; Read-only local Matrix fixture. No real credentials, joins, or message sends.
(in-package #:py4cl3-scenarios)

(defscenario "matrix-room-history"
  :summary "Read Matrix room history as native CL message objects."
  :requires ("matrix-python-sdk")
  :fixtures ("matrix-local-server")
  :run
  (mx:with-client (client :homeserver (fixture-value "matrix-url")
                         :token (fixture-value "matrix-token"))
    (mx:recent-messages client (fixture-value "matrix-room")
                        :limit 2 :order :chronological))
  :checks
  ((:path ("result" 0 "body") :op "equal" :value "older")
   (:path ("result" 1 "body") :op "equal" :value "newer")
   (:path ("result") :op "length-range" :minimum 2 :maximum 2)
   (:path ("observations" "message_sends") :op "equal" :value 0)
   (:path ("observations" "external_connections") :op "equal" :value 0)
   (:path ("observations" "client_closed") :op "equal" :value t)
   (:path ("observations" "messages_are_native_records") :op "equal" :value t)))
