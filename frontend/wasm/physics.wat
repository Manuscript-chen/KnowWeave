;; KnowWeave Graph N-Body Repulsion Kernel (WebAssembly Text Format)
;; Memory layout (Float64Array view at byte offset 0):
;;   [0 .. n-1]     : x
;;   [n .. 2n-1]    : y
;;   [2n .. 3n-1]   : vx
;;   [3n .. 4n-1]   : vy
(module
  (memory (export "memory") 2)
  (func (export "step_repulsion") (param $n i32) (param $rep f64)
    (local $i i32) (local $j i32)
    (local $xi f64) (local $yi f64) (local $dx f64) (local $dy f64)
    (local $d2 f64) (local $d f64) (local $f f64) (local $fx f64) (local $fy f64)
    (local $off_y i32) (local $off_vx i32) (local $off_vy i32)
    (local $pi i32) (local $pj i32)
    (local.set $off_y (i32.shl (local.get $n) (i32.const 3)))
    (local.set $off_vx (i32.mul (local.get $off_y) (i32.const 2)))
    (local.set $off_vy (i32.mul (local.get $off_y) (i32.const 3)))
    (local.set $i (i32.const 0))
    (block $break_i
      (loop $loop_i
        (br_if $break_i (i32.ge_s (local.get $i) (local.get $n)))
        (local.set $pi (i32.shl (local.get $i) (i32.const 3)))
        (local.set $xi (f64.load (local.get $pi)))
        (local.set $yi (f64.load (i32.add (local.get $off_y) (local.get $pi))))
        (local.set $j (i32.add (local.get $i) (i32.const 1)))
        (block $break_j
          (loop $loop_j
            (br_if $break_j (i32.ge_s (local.get $j) (local.get $n)))
            (local.set $pj (i32.shl (local.get $j) (i32.const 3)))
            (local.set $dx (f64.sub (local.get $xi) (f64.load (local.get $pj))))
            (local.set $dy (f64.sub (local.get $yi) (f64.load (i32.add (local.get $off_y) (local.get $pj)))))
            (local.set $d2 (f64.add (f64.add (f64.mul (local.get $dx) (local.get $dx)) (f64.mul (local.get $dy) (local.get $dy))) (f64.const 4.0)))
            (local.set $d (f64.sqrt (local.get $d2)))
            (local.set $f (f64.div (local.get $rep) (local.get $d2)))
            (local.set $fx (f64.mul (f64.div (local.get $dx) (local.get $d)) (local.get $f)))
            (local.set $fy (f64.mul (f64.div (local.get $dy) (local.get $d)) (local.get $f)))
            ;; vx[i] += fx; vy[i] += fy; vx[j] -= fx; vy[j] -= fy
            (f64.store (i32.add (local.get $off_vx) (local.get $pi))
              (f64.add (f64.load (i32.add (local.get $off_vx) (local.get $pi))) (local.get $fx)))
            (f64.store (i32.add (local.get $off_vy) (local.get $pi))
              (f64.add (f64.load (i32.add (local.get $off_vy) (local.get $pi))) (local.get $fy)))
            (f64.store (i32.add (local.get $off_vx) (local.get $pj))
              (f64.sub (f64.load (i32.add (local.get $off_vx) (local.get $pj))) (local.get $fx)))
            (f64.store (i32.add (local.get $off_vy) (local.get $pj))
              (f64.sub (f64.load (i32.add (local.get $off_vy) (local.get $pj))) (local.get $fy)))
            (local.set $j (i32.add (local.get $j) (i32.const 1)))
            (br $loop_j)
          )
        )
        (local.set $i (i32.add (local.get $i) (i32.const 1)))
        (br $loop_i)
      )
    )
  )
)
