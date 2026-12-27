;;; POSIX timestamps with a cached ABI type and reentrant stack-local storage.
(sb-alien:define-alien-type benchmark-timespec
 (sb-alien:struct benchmark-timespec (seconds sb-alien:long) (nanos sb-alien:long)))
(unless (and (= 64 (sb-alien:alien-size sb-alien:long))
             (= 128 (sb-alien:alien-size benchmark-timespec)))
 (error "The benchmark clock requires a 64-bit POSIX timespec ABI."))
(declaim (inline benchmark-clock-gettime))
(sb-alien:define-alien-routine ("clock_gettime" benchmark-clock-gettime) sb-alien:int
 (clock sb-alien:int) (value sb-alien:system-area-pointer))
(defun benchmark-time (clock)
 (declare (optimize (speed 3) (safety 2) (debug 1))
          (type (signed-byte 32) clock))
 (sb-alien:with-alien ((value benchmark-timespec))
  (unless (zerop (benchmark-clock-gettime clock (sb-alien:alien-sap (sb-alien:addr value))))
   (error "clock_gettime failed"))
  (+ (* (sb-alien:slot value 'seconds) 1000000000) (sb-alien:slot value 'nanos))))
