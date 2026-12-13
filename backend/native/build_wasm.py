"""将 physics.wat 对应的 N-Body 斥力核编码为标准 WebAssembly 二进制 (frontend/wasm/physics.wasm)。"""
from __future__ import annotations

import struct
from pathlib import Path


def uleb(v: int) -> bytes:
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def sleb(v: int) -> bytes:
    out = bytearray()
    more = True
    while more:
        b = v & 0x7F
        v >>= 7
        if (v == 0 and (b & 0x40) == 0) or (v == -1 and (b & 0x40) != 0):
            more = False
        else:
            b |= 0x80
        out.append(b)
    return bytes(out)


def section(sec_id: int, payload: bytes) -> bytes:
    return bytes([sec_id]) + uleb(len(payload)) + payload


def vec(items: list[bytes]) -> bytes:
    return uleb(len(items)) + b"".join(items)


def f64(val: float) -> bytes:
    return b"\x44" + struct.pack("<d", val)


def i32c(val: int) -> bytes:
    return b"\x41" + sleb(val)


def lg(idx: int) -> bytes:
    return b"\x20" + uleb(idx)


def ls(idx: int) -> bytes:
    return b"\x21" + uleb(idx)


def f64_load() -> bytes:
    return b"\x2b\x03\x00"  # align=8 (2^3), offset=0


def f64_store() -> bytes:
    return b"\x39\x03\x00"


def build() -> bytes:
    # Params: 0:$n(i32), 1:$rep(f64)
    # Locals:
    #   i32 x 7 -> 2:$i, 3:$j, 4:$off_y, 5:$off_vx, 6:$off_vy, 7:$pi, 8:$pj
    #   f64 x 9 -> 9:$xi, 10:$yi, 11:$dx, 12:$dy, 13:$d2, 14:$d, 15:$f, 16:$fx, 17:$fy
    locals_decl = vec([
        uleb(7) + b"\x7f",  # 7 x i32
        uleb(9) + b"\x7c",  # 9 x f64
    ])

    i, j, off_y, off_vx, off_vy, pi, pj = 2, 3, 4, 5, 6, 7, 8
    xi, yi, dx, dy, d2, d, f, fx, fy = 9, 10, 11, 12, 13, 14, 15, 16, 17

    ADD32, MUL32, SHL32, GE_S = b"\x6a", b"\x6c", b"\x74", b"\x4e"
    FADD, FSUB, FMUL, FDIV, FSQRT = b"\xa0", b"\xa1", b"\xa2", b"\xa3", b"\x9f"

    code = b"".join([
        lg(0), i32c(3), SHL32, ls(off_y),
        lg(off_y), i32c(2), MUL32, ls(off_vx),
        lg(off_y), i32c(3), MUL32, ls(off_vy),
        i32c(0), ls(i),
        b"\x02\x40",  # block $break_i
        b"\x03\x40",  # loop $loop_i
        lg(i), lg(0), GE_S, b"\x0d\x01",  # br_if 1 ($break_i)
        lg(i), i32c(3), SHL32, ls(pi),
        lg(pi), f64_load(), ls(xi),
        lg(off_y), lg(pi), ADD32, f64_load(), ls(yi),
        lg(i), i32c(1), ADD32, ls(j),
        b"\x02\x40",  # block $break_j
        b"\x03\x40",  # loop $loop_j
        lg(j), lg(0), GE_S, b"\x0d\x01",  # br_if 1 ($break_j)
        lg(j), i32c(3), SHL32, ls(pj),
        lg(xi), lg(pj), f64_load(), FSUB, ls(dx),
        lg(yi), lg(off_y), lg(pj), ADD32, f64_load(), FSUB, ls(dy),
        lg(dx), lg(dx), FMUL, lg(dy), lg(dy), FMUL, FADD, f64(4.0), FADD, ls(d2),
        lg(d2), FSQRT, ls(d),
        lg(1), lg(d2), FDIV, ls(f),
        lg(dx), lg(d), FDIV, lg(f), FMUL, ls(fx),
        lg(dy), lg(d), FDIV, lg(f), FMUL, ls(fy),
        # vx[i] += fx
        lg(off_vx), lg(pi), ADD32, lg(off_vx), lg(pi), ADD32, f64_load(), lg(fx), FADD, f64_store(),
        # vy[i] += fy
        lg(off_vy), lg(pi), ADD32, lg(off_vy), lg(pi), ADD32, f64_load(), lg(fy), FADD, f64_store(),
        # vx[j] -= fx
        lg(off_vx), lg(pj), ADD32, lg(off_vx), lg(pj), ADD32, f64_load(), lg(fx), FSUB, f64_store(),
        # vy[j] -= fy
        lg(off_vy), lg(pj), ADD32, lg(off_vy), lg(pj), ADD32, f64_load(), lg(fy), FSUB, f64_store(),
        lg(j), i32c(1), ADD32, ls(j),
        b"\x0c\x00",  # br 0 ($loop_j)
        b"\x0b",      # end loop_j
        b"\x0b",      # end block break_j
        lg(i), i32c(1), ADD32, ls(i),
        b"\x0c\x00",  # br 0 ($loop_i)
        b"\x0b",      # end loop_i
        b"\x0b",      # end block break_i
        b"\x0b",      # end func
    ])

    func_body = locals_decl + code
    type_sec = section(1, vec([b"\x60\x02\x7f\x7c\x00"]))  # (i32, f64) -> ()
    func_sec = section(3, vec([uleb(0)]))
    mem_sec = section(5, vec([b"\x00" + uleb(2)]))         # min 2 pages (128KB)
    exp_sec = section(7, vec([
        uleb(6) + b"memory\x02\x00",
        uleb(14) + b"step_repulsion\x00\x00",
    ]))
    code_sec = section(10, vec([uleb(len(func_body)) + func_body]))

    return b"\x00asm\x01\x00\x00\x00" + type_sec + func_sec + mem_sec + exp_sec + code_sec


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent.parent / "frontend" / "wasm" / "physics.wasm"
    out.parent.mkdir(parents=True, exist_ok=True)
    data = build()
    out.write_bytes(data)
    print(f"Wrote {out} ({len(data)} bytes)")
