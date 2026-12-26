;;; KataGo is an engine. GO is a proposed thin frontend to its JSON analysis API.
;;; Assets must already be provisioned and explicitly trusted. Never auto-download.
(in-package #:py4cl3-scenarios)

(defscenario "katago-position-analysis"
  :summary "Ask KataGo for candidate moves from a native CL position description."
  :requires ("authorized-katago-engine")
  :fixtures ("katago" "katago-model" "katago-analysis.cfg")
  :run
  (go:with-engine (engine :executable (fixture-path "katago")
                         :model (fixture-path "katago-model")
                         :config (fixture-path "katago-analysis.cfg"))
    (go:analyze engine
      (go:position :size 9 :komi 6.5d0
                   :moves '((:black "D4") (:white "E4")))
      :visits 32))
  :checks
  ((:path ("result" "candidates") :op "length-range" :minimum 1 :maximum 80)
   (:path ("result" "winrate") :op "finite-range" :minimum 0 :maximum 1)
   (:path ("observations" "moves_legal") :op "equal" :value t)
   (:path ("observations" "automatic_replays") :op "equal" :value 0)
   (:path ("observations" "owned_engine_stopped") :op "equal" :value t)))
