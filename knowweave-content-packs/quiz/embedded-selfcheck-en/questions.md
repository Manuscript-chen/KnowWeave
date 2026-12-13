# Embedded systems self-check questions (Learn Embedded Systems, CC BY-SA 4.0)

> Source: Learn Embedded Systems by erinjense, https://erinjense.github.io/Learn-Embedded-Systems/ (repo https://github.com/erinjense/Learn-Embedded-Systems), licensed CC BY-SA 4.0. Redistributed with attribution; this extracted file is also CC BY-SA 4.0.
> The source lists these under "Check yourself" and does not publish answers. The `answer` field is empty: use them as short-answer / oral-check items, or let the KnowWeave tutor grade them.
> Format: KnowWeave `import_questions` JSON (`{"questions":[...]}`) and Markdown (`## ` per question, `知识点:` line).

## 1. Electronics basics

If an LED drops 2 V and you want 10 mA from 3.3 V, what resistor do you use? What power does it dissipate?

知识点：嵌入式系统, Electronics basics

## 2. Electronics basics

What does a pull-up resistor do, and what happens to a button input without one?

知识点：嵌入式系统, Electronics basics

## 3. Electronics basics

A sensor outputs 5 V logic. Your microcontroller runs at 3.3 V. Name two things you could do.

知识点：嵌入式系统, Electronics basics

## 4. Electronics basics

Where in a datasheet would you look to find the maximum current a GPIO pin can source?

知识点：嵌入式系统, Electronics basics

## 5. C for embedded

What is the difference between `char *p` and `char p[]` as function parameters? As global definitions?

知识点：嵌入式系统, C for embedded

## 6. C for embedded

Why does `uint8_t a = 200, b = 100; uint8_t c = a + b;` not overflow the way you might expect? What is the type of `a + b`?

知识点：嵌入式系统, C for embedded

## 7. C for embedded

What does `volatile` promise, and what does it *not* promise about concurrency?

知识点：嵌入式系统, C for embedded

## 8. C for embedded

Why is `int` a bad choice for a value that must be exactly 32 bits on every platform?

知识点：嵌入式系统, C for embedded

## 9. C for embedded

Give one example of undefined behavior and one of implementation-defined behavior.

知识点：嵌入式系统, C for embedded

## 10. First board (Pico)

What does the BOOTSEL button do, and what happens between plugging in the board and your `main()` running?

知识点：嵌入式系统, First board (Pico)

## 11. First board (Pico)

Why must the register pointers in Checkpoint 3.3 be `volatile`?

知识点：嵌入式系统, First board (Pico)

## 12. First board (Pico)

What is the difference between the IO_BANK0 function select and the SIO output enable? Why do both exist?

知识点：嵌入式系统, First board (Pico)

## 13. First board (Pico)

What does the Debug Probe connect to on the Pico 2, and what protocol does it speak?

知识点：嵌入式系统, First board (Pico)

## 14. First board (Pico)

Roughly how much does a 100 ms busy-wait delay depend on the compiler's optimization level, and why is that a problem?

知识点：嵌入式系统, First board (Pico)

## 15. How an MCU works

What is in the first two words of a Cortex-M vector table, and why does the hardware need them before any code runs?

知识点：嵌入式系统, How an MCU works

## 16. How an MCU works

What is the difference between the core's registers and a peripheral's registers?

知识点：嵌入式系统, How an MCU works

## 17. How an MCU works

Why can a Cortex-M fetch an instruction and read data at the same time, and what is the cost of that design?

知识点：嵌入式系统, How an MCU works

## 18. How an MCU works

The Pico 2 runs code from external flash. What does "execute in place" mean and why is there a cache in front of it?

知识点：嵌入式系统, How an MCU works

## 19. How an MCU works

Your team is building a battery-powered sensor that sends one reading an hour. MCU, SoC, or SBC? Why?

知识点：嵌入式系统, How an MCU works

## 20. Peripherals: GPIO, timers, ADC, interrupts

Why does an I2C bus need open-drain outputs and pull-up resistors rather than push-pull?

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 21. Peripherals: GPIO, timers, ADC, interrupts

A 16-bit timer runs from a 150 MHz clock. What prescaler and compare value give a 1 Hz interrupt?

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 22. Peripherals: GPIO, timers, ADC, interrupts

A 12-bit ADC with a 3.3 V reference reads 2048. What voltage is that, and what is one LSB in millivolts?

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 23. Peripherals: GPIO, timers, ADC, interrupts

Name three things an interrupt handler should never do.

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 24. Peripherals: GPIO, timers, ADC, interrupts

What happens if you clear an interrupt flag *after* the work instead of before, and the event fires again in between?

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 25. Peripherals: GPIO, timers, ADC, interrupts

Why does a watchdog in the main loop not catch a stuck interrupt handler, and what does?

知识点：嵌入式系统, Peripherals: GPIO, timers, ADC, interrupts

## 26. Communication: UART, SPI, I2C, CAN

A UART is set to 115200 baud, 8N1. How long does one byte take on the wire, and how many bits are that?

知识点：嵌入式系统, Communication: UART, SPI, I2C, CAN

## 27. Communication: UART, SPI, I2C, CAN

Why does SPI need a chip select line and I2C does not?

知识点：嵌入式系统, Communication: UART, SPI, I2C, CAN

## 28. Communication: UART, SPI, I2C, CAN

What does an I2C NACK after the address byte mean? After a data byte?

知识点：嵌入式系统, Communication: UART, SPI, I2C, CAN

## 29. Communication: UART, SPI, I2C, CAN

Why can you not just connect an RS-485 transceiver to a UART and forget about it? What does firmware have to control?

知识点：嵌入式系统, Communication: UART, SPI, I2C, CAN

## 30. Communication: UART, SPI, I2C, CAN

Two nodes on a CAN bus transmit at the same instant. Who wins, and how is that decided without a master?

知识点：嵌入式系统, Communication: UART, SPI, I2C, CAN

## 31. Toolchain and build

What is the difference between the `.data` and `.bss` sections, and what does startup code do with each?

知识点：嵌入式系统, Toolchain and build

## 32. Toolchain and build

Why does the vector table have to be at a specific address, and what is in its first entry?

知识点：嵌入式系统, Toolchain and build

## 33. Toolchain and build

A global `int counter = 5;` reads as 0 at runtime. Name two causes in the toolchain.

知识点：嵌入式系统, Toolchain and build

## 34. Toolchain and build

What does the linker do when two object files define the same symbol? What does `weak` change?

知识点：嵌入式系统, Toolchain and build

## 35. Toolchain and build

Your binary is 4 KB too big for flash. Name three things you would check in the map file.

知识点：嵌入式系统, Toolchain and build

## 36. STM32

Which document tells you the maximum current a GPIO can sink? Which tells you the bit that enables the GPIO port clock? Which tells you how SysTick works?

知识点：嵌入式系统, STM32

## 37. STM32

Why does every STM32 peripheral need its clock enabled in the RCC before you can touch its registers, and what happens if you forget?

知识点：嵌入式系统, STM32

## 38. STM32

What does `HAL_Delay()` depend on, and why does it stop working inside a higher-priority interrupt?

知识点：嵌入式系统, STM32

## 39. STM32

What does CubeMX generate, and what would you have to write by hand without it?

知识点：嵌入式系统, STM32

## 40. Firmware architecture

Why should the application layer not include the vendor's HAL header? What does it cost you when it does?

知识点：嵌入式系统, Firmware architecture

## 41. Firmware architecture

Explain how a single-producer, single-consumer ring buffer can be safe between an ISR and `main()` without disabling interrupts. What assumption makes it work?

知识点：嵌入式系统, Firmware architecture

## 42. Firmware architecture

What is wrong with a `switch` on a state variable where each case has nested `if`s on flags? What does a table-driven or hierarchical state machine buy you?

知识点：嵌入式系统, Firmware architecture

## 43. Firmware architecture

How do you unit test a function that writes to a hardware register?

知识点：嵌入式系统, Firmware architecture

## 44. Firmware architecture

A firmware update loses power halfway. Describe what a well-designed bootloader does on next boot.

知识点：嵌入式系统, Firmware architecture

## 45. RTOS and real time

A system samples audio at 48 kHz and updates a display at 30 Hz. Which is hard real time, which is soft, and why?

知识点：嵌入式系统, RTOS and real time

## 46. RTOS and real time

What is the difference between a binary semaphore and a mutex, and why should an ISR never take a mutex?

知识点：嵌入式系统, RTOS and real time

## 47. RTOS and real time

Describe priority inversion in two sentences, and name the standard fix.

知识点：嵌入式系统, RTOS and real time

## 48. RTOS and real time

Two tasks each take mutex A then mutex B, but in opposite order. What happens, and what is the rule that prevents it?

知识点：嵌入式系统, RTOS and real time

## 49. RTOS and real time

Why does an RTOS need per-task stacks, and how do you decide how big each one is?

知识点：嵌入式系统, RTOS and real time
