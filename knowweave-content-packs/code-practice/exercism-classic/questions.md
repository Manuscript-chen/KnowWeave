# 经典编程练习：Exercism problem-specifications（34 题，英文原题）

> 来源：https://github.com/exercism/problem-specifications ，MIT License（见 LICENSE）。题面为英文。
> 每题附官方题面（introduction/instructions 或 description）和 canonical-data.json 标准测试用例，可作为代码练习的题面与判题数据。

## exercism-binary 【Exercism 经典编程练习：Binary】（主题：进制转换（二进制→十进制））

#### Instructions

Convert a binary number, represented as a string (e.g. '101010'), to its decimal equivalent using first principles.

Implement binary to decimal conversion.
Given a binary input string, your program should produce a decimal output.
The program should handle invalid inputs.

#### Note

- Implement the conversion yourself.
  Do not use something else to perform the conversion for you.

#### About Binary (Base-2)

Decimal is a base-10 system.

A number 23 in base 10 notation can be understood as a linear combination of powers of 10:

- The rightmost digit gets multiplied by 10^0 = 1
- The next number gets multiplied by 10^1 = 10
- ...
- The nth number gets multiplied by 10^_(n-1)_.
- All these values are summed.

So: `23 => 2*10^1 + 3*10^0 => 2*10 + 3*1 = 23 base 10`

Binary is similar, but uses powers of 2 rather than powers of 10.

So: `101 => 1*2^2 + 0*2^1 + 1*2^0 => 1*4 + 0*2 + 1*1 => 4 + 1 => 5 base 10`.

答案：（编程题：编写程序实现上述要求；参考测试用例 15 个，见 code-practice/exercism-classic/binary/canonical-data.json）
知识点：数据结构与算法, 编程练习, 进制转换（二进制→十进制）

## exercism-octal 【Exercism 经典编程练习：Octal】（主题：进制转换（八进制→十进制））

#### Instructions

Convert an octal number, represented as a string (e.g. '1735263'), to its decimal equivalent using first principles (i.e. no, you may not use built-in or external libraries to accomplish the conversion).

Implement octal to decimal conversion.
Given an octal input string, your program should produce a decimal output.

#### Note

- Implement the conversion yourself.
  Do not use something else to perform the conversion for you.
- Treat invalid input as octal 0.

#### About Octal (Base-8)

Decimal is a base-10 system.

A number 233 in base 10 notation can be understood
as a linear combination of powers of 10:

- The rightmost digit gets multiplied by 10^0 = 1
- The next number gets multiplied by 10^1 = 10
- ...
- The nth number gets multiplied by 10^_(n-1)_.
- All these values are summed.

So:

```text
   233 # decimal
 = 2*10^2 + 3*10^1 + 3*10^0
 = 2*100  + 3*10   + 3*1
```

Octal is similar, but uses powers of 8 rather than powers of 10.

So:

```text
   233 # octal
 = 2*8^2 + 3*8^1 + 3*8^0
 = 2*64  + 3*8   + 3*1
 = 128   + 24    + 3
 = 155
```

答案：（编程题：编写程序实现上述要求）
知识点：数据结构与算法, 编程练习, 进制转换（八进制→十进制）

## exercism-trinary 【Exercism 经典编程练习：Trinary】（主题：进制转换（三进制→十进制））

#### Instructions

Convert a trinary number, represented as a string (e.g. '102012'), to its decimal equivalent using first principles.

The program should consider strings specifying an invalid trinary as the value 0.

Trinary numbers contain three symbols: 0, 1, and 2.

The last place in a trinary number is the 1's place.
The second to last is the 3's place, the third to last is the 9's place, etc.

```shell
#### "102012"
    1       0       2       0       1       2    # the number
1*3^5 + 0*3^4 + 2*3^3 + 0*3^2 + 1*3^1 + 2*3^0    # the value
  243 +     0 +    54 +     0 +     3 +     2 =  302
```

If your language provides a method in the standard library to perform the conversion, pretend it doesn't exist and implement it yourself.

答案：（编程题：编写程序实现上述要求；参考测试用例 11 个，见 code-practice/exercism-classic/trinary/canonical-data.json）
知识点：数据结构与算法, 编程练习, 进制转换（三进制→十进制）

## exercism-hexadecimal 【Exercism 经典编程练习：Hexadecimal】（主题：进制转换（十六进制→十进制））

#### Instructions

Convert a hexadecimal number, represented as a string (e.g. "10af8c"), to its decimal equivalent using first principles (i.e. no, you may not use built-in or external libraries to accomplish the conversion).

On the web we use hexadecimal to represent colors, e.g. green: 008000, teal: 008080, navy: 000080).

The program should handle invalid hexadecimal strings.

答案：（编程题：编写程序实现上述要求）
知识点：数据结构与算法, 编程练习, 进制转换（十六进制→十进制）

## exercism-all-your-base 【Exercism 经典编程练习：All Your Base】（主题：任意进制转换）

#### Introduction

You've just been hired as professor of mathematics.
Your first week went well, but something is off in your second week.
The problem is that every answer given by your students is wrong!
Luckily, your math skills have allowed you to identify the problem: the student answers _are_ correct, but they're all in base 2 (binary)!
Amazingly, it turns out that each week, the students use a different base.
To help you quickly verify the student answers, you'll be building a tool to translate between bases.

#### Instructions

Convert a sequence of digits in one base, representing a number, into a sequence of digits in another base, representing the same number.

> **Note:** Try to implement the conversion yourself.
Do not use something else to perform the conversion for you.


#### About [Positional Notation][positional-notation]

In positional notation, a number in base **b** can be understood as a linear combination of powers of **b**.

The number 42, _in base 10_, means:

`(4 × 10¹) + (2 × 10⁰)`

The number 101010, _in base 2_, means:

`(1 × 2⁵) + (0 × 2⁴) + (1 × 2³) + (0 × 2²) + (1 × 2¹) + (0 × 2⁰)`

The number 1120, _in base 3_, means:

`(1 × 3³) + (1 × 3²) + (2 × 3¹) + (0 × 3⁰)`

_Yes. Those three numbers above are exactly the same. Congratulations!_

[positional-notation]: https://en.wikipedia.org/wiki/Positional_notation

答案：（编程题：编写程序实现上述要求；参考测试用例 21 个，见 code-practice/exercism-classic/all-your-base/canonical-data.json）
知识点：数据结构与算法, 编程练习, 任意进制转换

## exercism-roman-numerals 【Exercism 经典编程练习：Roman Numerals】（主题：罗马数字）

#### Introduction

Today, most people in the world use Arabic numerals (0–9).
But if you travelled back two thousand years, you'd find that most Europeans were using Roman numerals instead.

To write a Roman numeral we use the following Latin letters, each of which has a value:

| M    | D   | C   | L   | X   | V   | I   |
| ---- | --- | --- | --- | --- | --- | --- |
| 1000 | 500 | 100 | 50  | 10  | 5   | 1   |

A Roman numeral is a sequence of these letters, and its value is the sum of the letters' values.
For example, `XVIII` has the value 18 (`10 + 5 + 1 + 1 + 1 = 18`).

There's one rule that makes things trickier though, and that's that **the same letter cannot be used more than three times in succession**.
That means that we can't express numbers such as 4 with the seemingly natural `IIII`.
Instead, for those numbers, we use a subtraction method between two letters.
So we think of `4` not as `1 + 1 + 1 + 1` but instead as `5 - 1`.
And slightly confusingly to our modern thinking, we write the smaller number first.
This applies only in the following cases: 4 (`IV`), 9 (`IX`), 40 (`XL`), 90 (`XC`), 400 (`CD`) and 900 (`CM`).

Order matters in Roman numerals!
Letters (and the special compounds above) must be ordered by decreasing value from left to right.

Here are some examples:

```text
 105 => CV
---- => --
 100 => C
+  5 =>  V
```

```text
 106 => CVI
---- => --
 100 => C
+  5 =>  V
+  1 =>   I
```

```text
 104 => CIV
---- => ---
 100 => C
+  4 =>  IV
```

And a final more complex example:

```text
 1996 => MCMXCVI
----- => -------
 1000 => M
+ 900 =>  CM
+  90 =>    XC
+   5 =>      V
+   1 =>       I
```

#### Instructions

Your task is to convert a number from Arabic numerals to Roman numerals.

For this exercise, we are only concerned about traditional Roman numerals, in which the largest number is MMMCMXCIX (or 3,999).

> **Note:** There are lots of different ways to convert between Arabic and Roman numerals.
We recommend taking a naive approach first to familiarise yourself with the concept of Roman numerals and then search for more efficient methods.

Make sure to check out our Deep Dive video at the end to explore the different approaches you can take!

答案：（编程题：编写程序实现上述要求；参考测试用例 27 个，见 code-practice/exercism-classic/roman-numerals/canonical-data.json）
知识点：数据结构与算法, 编程练习, 罗马数字

## exercism-leap 【Exercism 经典编程练习：Leap】（主题：条件判断（闰年））

#### Introduction

A leap year (in the Gregorian calendar) occurs:

- In every year that is evenly divisible by 4.
- Unless the year is evenly divisible by 100, in which case it's only a leap year if the year is also evenly divisible by 400.

Some examples:

- 1997 was not a leap year as it's not divisible by 4.
- 1900 was not a leap year as it's not divisible by 400.
- 2000 was a leap year!

> **Note:** For a delightful, four-minute explanation of the whole phenomenon of leap years, check out [this YouTube video](https://www.youtube.com/watch?v=xX96xng7sAE).

#### Instructions

Your task is to determine whether a given year is a leap year.

答案：（编程题：编写程序实现上述要求；参考测试用例 9 个，见 code-practice/exercism-classic/leap/canonical-data.json）
知识点：数据结构与算法, 编程练习, 条件判断（闰年）

## exercism-collatz-conjecture 【Exercism 经典编程练习：Collatz Conjecture】（主题：循环与递推）

#### Introduction

One evening, you stumbled upon an old notebook filled with cryptic scribbles, as though someone had been obsessively chasing an idea.
On one page, a single question stood out: **Can every number find its way to 1?**
It was tied to something called the **Collatz Conjecture**, a puzzle that has baffled thinkers for decades.

The rules were deceptively simple.
Pick any positive integer.

- If it's even, divide it by 2.
- If it's odd, multiply it by 3 and add 1.

Then, repeat these steps with the result, continuing indefinitely.

Curious, you picked number 12 to test and began the journey:

12 ➜ 6 ➜ 3 ➜ 10 ➜ 5 ➜ 16 ➜ 8 ➜ 4 ➜ 2 ➜ 1

Counting from the second number (6), it took 9 steps to reach 1, and each time the rules repeated, the number kept changing.
At first, the sequence seemed unpredictable — jumping up, down, and all over.
Yet, the conjecture claims that no matter the starting number, we'll always end at 1.

It was fascinating, but also puzzling.
Why does this always seem to work?
Could there be a number where the process breaks down, looping forever or escaping into infinity?
The notebook suggested solving this could reveal something profound — and with it, fame, [fortune][collatz-prize], and a place in history await whoever could unlock its secrets.

[collatz-prize]: https://mathprize.net/posts/collatz-conjecture/

#### Instructions

Given a positive integer, return the number of steps it takes to reach 1 according to the rules of the Collatz Conjecture.

答案：（编程题：编写程序实现上述要求；参考测试用例 8 个，见 code-practice/exercism-classic/collatz-conjecture/canonical-data.json）
知识点：数据结构与算法, 编程练习, 循环与递推

## exercism-grains 【Exercism 经典编程练习：Grains】（主题：递推 / 等比数列（棋盘麦粒））

#### Introduction

There once was a wise servant who saved the life of a prince.
The king promised to pay whatever the servant could dream up.
Knowing that the king loved chess, the servant told the king he would like to have grains of wheat.
One grain on the first square of a chessboard, with the number of grains doubling on each successive square.

#### Instructions

Calculate the number of grains of wheat on a chessboard.

A chessboard has 64 squares.
Square 1 has one grain, square 2 has two grains, square 3 has four grains, and so on, doubling each time.

Write code that calculates:

- the number of grains on a given square
- the total number of grains on the chessboard

答案：（编程题：编写程序实现上述要求；参考测试用例 11 个，见 code-practice/exercism-classic/grains/canonical-data.json）
知识点：数据结构与算法, 编程练习, 递推 / 等比数列（棋盘麦粒）

## exercism-hamming 【Exercism 经典编程练习：Hamming】（主题：字符串比较（汉明距离））

#### Introduction

Your body is made up of cells that contain DNA.
Those cells regularly wear out and need replacing, which they achieve by dividing into daughter cells.
In fact, the average human body experiences about 10 quadrillion cell divisions in a lifetime!

When cells divide, their DNA replicates too.
Sometimes during this process mistakes happen and single pieces of DNA get encoded with the incorrect information.
If we compare two strands of DNA and count the differences between them, we can see how many mistakes occurred.
This is known as the "Hamming distance".

The Hamming distance is useful in many areas of science, not just biology, so it's a nice phrase to be familiar with :)

#### Instructions

Calculate the Hamming distance between two DNA strands.

We read DNA using the letters C, A, G and T.
Two strands might look like this:

    GAGCCTACTAACGGGAT
    CATCGTAATGACGGCCT
    ^ ^ ^  ^ ^    ^^

They have 7 differences, and therefore the Hamming distance is 7.

#### Implementation notes

The Hamming distance is only defined for sequences of equal length, so an attempt to calculate it between sequences of different lengths should not work.

答案：（编程题：编写程序实现上述要求；参考测试用例 15 个，见 code-practice/exercism-classic/hamming/canonical-data.json）
知识点：数据结构与算法, 编程练习, 字符串比较（汉明距离）

## exercism-difference-of-squares 【Exercism 经典编程练习：Difference of Squares】（主题：循环求和）

#### Instructions

Find the difference between the square of the sum and the sum of the squares of the first N natural numbers.

The square of the sum of the first ten natural numbers is
(1 + 2 + ... + 10)² = 55² = 3025.

The sum of the squares of the first ten natural numbers is
1² + 2² + ... + 10² = 385.

Hence the difference between the square of the sum of the first ten natural numbers and the sum of the squares of the first ten natural numbers is 3025 - 385 = 2640.

You are not expected to discover an efficient solution to this yourself from first principles; research is allowed, indeed, encouraged.
Finding the best algorithm for the problem is a key skill in software engineering.

答案：（编程题：编写程序实现上述要求；参考测试用例 9 个，见 code-practice/exercism-classic/difference-of-squares/canonical-data.json）
知识点：数据结构与算法, 编程练习, 循环求和

## exercism-sieve 【Exercism 经典编程练习：Sieve】（主题：素数筛（埃氏筛））

#### Introduction

You bought a big box of random computer parts at a garage sale.
You've started putting the parts together to build custom computers.

You want to test the performance of different combinations of parts, and decide to create your own benchmarking program to see how your computers compare.
You choose the famous "Sieve of Eratosthenes" algorithm, an ancient algorithm, but one that should push your computers to the limits.

#### Instructions

Your task is to create a program that implements the Sieve of Eratosthenes algorithm to find all prime numbers less than or equal to a given number.

A prime number is a number larger than 1 that is only divisible by 1 and itself.
For example, 2, 3, 5, 7, 11, and 13 are prime numbers.
By contrast, 6 is _not_ a prime number as it is not only divisible by 1 and itself, but also by 2 and 3.

To use the Sieve of Eratosthenes, first, write out all the numbers from 2 up to and including your given number.
Then, follow these steps:

1. Find the next unmarked number (skipping over marked numbers).
   This is a prime number.
2. Mark all the multiples of that prime number as **not** prime.

Repeat the steps until you've gone through every number.
At the end, all the unmarked numbers are prime.

> **Note:** The Sieve of Eratosthenes marks off multiples of each prime using addition (repeatedly adding the prime) or multiplication (directly computing its multiples), rather than checking each number for divisibility.

The tests don't check that you've implemented the algorithm, only that you've come up with the correct primes.


#### Example

Let's say you're finding the primes less than or equal to 10.

- Write out 2, 3, 4, 5, 6, 7, 8, 9, 10, leaving them all unmarked.

  ```text
  2 3 4 5 6 7 8 9 10
  ```

- 2 is unmarked and is therefore a prime.
  Mark 4, 6, 8 and 10 as "not prime".

  ```text
  2 3 [4] 5 [6] 7 [8] 9 [10]
  ↑
  ```

- 3 is unmarked and is therefore a prime.
  Mark 6 and 9 as not prime _(marking 6 is optional - as it's already been marked)_.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
    ↑
  ```

- 4 is marked as "not prime", so we skip over it.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
       ↑
  ```

- 5 is unmarked and is therefore a prime.
  Mark 10 as not prime _(optional - as it's already been marked)_.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
          ↑
  ```

- 6 is marked as "not prime", so we skip over it.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
             ↑
  ```

- 7 is unmarked and is therefore a prime.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
                ↑
  ```

- 8 is marked as "not prime", so we skip over it.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
                   ↑
  ```

- 9 is marked as "not prime", so we skip over it.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
                       ↑
  ```

- 10 is marked as "not prime", so we stop as there are no more numbers to check.

  ```text
  2 3 [4] 5 [6] 7 [8] [9] [10]
                           ↑
  ```

You've examined all the numbers and found that 2, 3, 5, and 7 are still unmarked, meaning they're the primes less than or equal to 10.

答案：（编程题：编写程序实现上述要求；参考测试用例 5 个，见 code-practice/exercism-classic/sieve/canonical-data.json）
知识点：数据结构与算法, 编程练习, 素数筛（埃氏筛）

## exercism-prime-factors 【Exercism 经典编程练习：Prime Factors】（主题：素因子分解）

#### Instructions

Compute the prime factors of a given natural number.

A prime number is only evenly divisible by itself and 1.

Note that 1 is not a prime number.

#### Example

What are the prime factors of 60?

- Our first divisor is 2.
  2 goes into 60, leaving 30.
- 2 goes into 30, leaving 15.
  - 2 doesn't go cleanly into 15.
    So let's move on to our next divisor, 3.
- 3 goes cleanly into 15, leaving 5.
  - 3 does not go cleanly into 5.
    The next possible factor is 4.
  - 4 does not go cleanly into 5.
    The next possible factor is 5.
- 5 does go cleanly into 5.
- We're left only with 1, so now, we're done.

Our successful divisors in that computation represent the list of prime factors of 60: 2, 2, 3, and 5.

You can check this yourself:

```text
2 * 2 * 3 * 5
= 4 * 15
= 60
```

Success!

答案：（编程题：编写程序实现上述要求；参考测试用例 12 个，见 code-practice/exercism-classic/prime-factors/canonical-data.json）
知识点：数据结构与算法, 编程练习, 素因子分解

## exercism-nth-prime 【Exercism 经典编程练习：Nth Prime】（主题：素数）

#### Instructions

Given a number n, determine what the nth prime is.

By listing the first six prime numbers: 2, 3, 5, 7, 11, and 13, we can see that the 6th prime is 13.

If your language provides methods in the standard library to deal with prime numbers, pretend they don't exist and implement them yourself.

答案：（编程题：编写程序实现上述要求；参考测试用例 5 个，见 code-practice/exercism-classic/nth-prime/canonical-data.json）
知识点：数据结构与算法, 编程练习, 素数

## exercism-largest-series-product 【Exercism 经典编程练习：Largest Series Product】（主题：滑动窗口 / 连续子串）

#### Introduction

You work for a government agency that has intercepted a series of encrypted communication signals from a group of bank robbers.
The signals contain a long sequence of digits.
Your team needs to use various digital signal processing techniques to analyze the signals and identify any patterns that may indicate the planning of a heist.

#### Instructions

Your task is to look for patterns in the long sequence of digits in the encrypted signal.

The technique you're going to use here is called the largest series product.

Let's define a few terms, first.

- **input**: the sequence of digits that you need to analyze
- **series**: a sequence of adjacent digits (those that are next to each other) that is contained within the input
- **span**: how many digits long each series is
- **product**: what you get when you multiply numbers together

Let's work through an example, with the input `"63915"`.

- To form a series, take adjacent digits in the original input.
- If you are working with a span of `3`, there will be three possible series:
  - `"639"`
  - `"391"`
  - `"915"`
- Then we need to calculate the product of each series:
  - The product of the series `"639"` is 162 (`6 × 3 × 9 = 162`)
  - The product of the series `"391"` is 27 (`3 × 9 × 1 = 27`)
  - The product of the series `"915"` is 45 (`9 × 1 × 5 = 45`)
- 162 is bigger than both 27 and 45, so the largest series product of `"63915"` is from the series `"639"`.
  So the answer is **162**.

答案：（编程题：编写程序实现上述要求；参考测试用例 18 个，见 code-practice/exercism-classic/largest-series-product/canonical-data.json）
知识点：数据结构与算法, 编程练习, 滑动窗口 / 连续子串

## exercism-matching-brackets 【Exercism 经典编程练习：Matching Brackets】（主题：栈（括号匹配））

#### Introduction

You're given the opportunity to write software for the Bracketeer™, an ancient but powerful mainframe.
The software that runs on it is written in a proprietary language.
Much of its syntax is familiar, but you notice _lots_ of brackets, braces and parentheses.
Despite the Bracketeer™ being powerful, it lacks flexibility.
If the source code has any unbalanced brackets, braces or parentheses, the Bracketeer™ crashes and must be rebooted.
To avoid such a scenario, you start writing code that can verify that brackets, braces, and parentheses are balanced before attempting to run it on the Bracketeer™.

#### Instructions

Given a string containing brackets `[]`, braces `{}`, parentheses `()`, or any combination thereof, verify that any and all pairs are matched and nested correctly.
Any other characters should be ignored.
For example, `"{what is (42)}?"` is balanced and `"[text}"` is not.

答案：（编程题：编写程序实现上述要求；参考测试用例 20 个，见 code-practice/exercism-classic/matching-brackets/canonical-data.json）
知识点：数据结构与算法, 编程练习, 栈（括号匹配）

## exercism-list-ops 【Exercism 经典编程练习：List Ops】（主题：列表基本操作（不用内置函数））

#### Instructions

Implement basic list operations.

In functional languages list operations like `length`, `map`, and `reduce` are very common.
Implement a series of basic list operations, without using existing functions.

The precise number and names of the operations to be implemented will be track dependent to avoid conflicts with existing names, but the general operations you will implement include:

- `append` (_given two lists, add all items in the second list to the end of the first list_);
- `concatenate` (_given a series of lists, combine all items in all lists into one flattened list_);
- `filter` (_given a predicate and a list, return the list of all items for which `predicate(item)` is True_);
- `length` (_given a list, return the total number of items within it_);
- `map` (_given a function and a list, return the list of the results of applying `function(item)` on all items_);
- `foldl` (_given a function, a list, and an initial accumulator, fold (reduce) each item into the accumulator from the left_);
- `foldr` (_given a function, a list, and an initial accumulator, fold (reduce) each item into the accumulator from the right_);
- `reverse` (_given a list, return a list with all the original items, but in reversed order_).

Note, the ordering in which arguments are passed to the fold functions (`foldl`, `foldr`) is significant.

答案：（编程题：编写程序实现上述要求；参考测试用例 29 个，见 code-practice/exercism-classic/list-ops/canonical-data.json）
知识点：数据结构与算法, 编程练习, 列表基本操作（不用内置函数）

## exercism-linked-list 【Exercism 经典编程练习：Linked List】（主题：双向链表）

#### Introduction

You are working on a project to develop a train scheduling system for a busy railway network.

You've been asked to develop a prototype for the train routes in the scheduling system.
Each route consists of a sequence of train stations that a given train stops at.

#### Instructions

Your team has decided to use a doubly linked list to represent each train route in the schedule.
Each station along the train's route will be represented by a node in the linked list.

You don't need to worry about arrival and departure times at the stations.
Each station will simply be represented by a number.

Routes can be extended, adding stations to the beginning or end of a route.
They can also be shortened by removing stations from the beginning or the end of a route.

Sometimes a station gets closed down, and in that case the station needs to be removed from the route, even if it is not at the beginning or end of the route.

The size of a route is measured not by how far the train travels, but by how many stations it stops at.

> **Note:** The linked list is a fundamental data structure in computer science, often used in the implementation of other data structures.
As the name suggests, it is a list of nodes that are linked together.
It is a list of "nodes", where each node links to its neighbor or neighbors.
In a **singly linked list** each node links only to the node that follows it.
In a **doubly linked list** each node links to both the node that comes before, as well as the node that comes after.

If you want to dig deeper into linked lists, check out [this article][intro-linked-list] that explains it using nice drawings.

[intro-linked-list]: https://medium.com/basecs/whats-a-linked-list-anyway-part-1-d8b7e6508b9d

答案：（编程题：编写程序实现上述要求；参考测试用例 19 个，见 code-practice/exercism-classic/linked-list/canonical-data.json）
知识点：数据结构与算法, 编程练习, 双向链表

## exercism-simple-linked-list 【Exercism 经典编程练习：Simple Linked List】（主题：单向链表 / 栈）

#### Introduction

You work for a music streaming company.

You've been tasked with creating a playlist feature for your music player application.

#### Instructions

Write a prototype of the music player application.

For the prototype, each song will simply be represented by a number.
Given a range of numbers (the song IDs), create a singly linked list.

Given a singly linked list, you should be able to reverse the list to play the songs in the opposite order.

> **Note:** The linked list is a fundamental data structure in computer science, often used in the implementation of other data structures.

The simplest kind of linked list is a **singly** linked list.
That means that each element (or "node") contains data, along with something that points to the next node in the list.

If you want to dig deeper into linked lists, check out [this article][intro-linked-list] that explains it using nice drawings.

[intro-linked-list]: https://medium.com/basecs/whats-a-linked-list-anyway-part-1-d8b7e6508b9d

答案：（编程题：编写程序实现上述要求；参考测试用例 29 个，见 code-practice/exercism-classic/simple-linked-list/canonical-data.json）
知识点：数据结构与算法, 编程练习, 单向链表 / 栈

## exercism-flatten-array 【Exercism 经典编程练习：Flatten Array】（主题：递归（嵌套列表展平））

#### Introduction

A shipment of emergency supplies has arrived, but there's a problem.
To protect from damage, the items — flashlights, first-aid kits, blankets — are packed inside boxes, and some of those boxes are nested several layers deep inside other boxes!

To be prepared for an emergency, everything must be easily accessible in one box.
Can you unpack all the supplies and place them into a single box, so they're ready when needed most?

#### Instructions

Take a nested array of any depth and return a fully flattened array.

Note that some language tracks may include null-like values in the input array, and the way these values are represented varies by track.
Such values should be excluded from the flattened array.

Additionally, the input may be of a different data type and contain different types, depending on the track.

Check the test suite for details.

#### Example

input: `[1, [2, 6, null], [[null, [4]], 5]]`

output: `[1, 2, 6, 4, 5]`

答案：（编程题：编写程序实现上述要求；参考测试用例 15 个，见 code-practice/exercism-classic/flatten-array/canonical-data.json）
知识点：数据结构与算法, 编程练习, 递归（嵌套列表展平）

## exercism-binary-search 【Exercism 经典编程练习：Binary Search】（主题：二分查找）

#### Introduction

You have stumbled upon a group of mathematicians who are also singer-songwriters.
They have written a song for each of their favorite numbers, and, as you can imagine, they have a lot of favorite numbers (like [0][zero] or [73][seventy-three] or [6174][kaprekars-constant]).

You are curious to hear the song for your favorite number, but with so many songs to wade through, finding the right song could take a while.
Fortunately, they have organized their songs in a playlist sorted by the title — which is simply the number that the song is about.

You realize that you can use a binary search algorithm to quickly find a song given the title.

[zero]: https://en.wikipedia.org/wiki/0
[seventy-three]: https://en.wikipedia.org/wiki/73_(number)
[kaprekars-constant]: https://en.wikipedia.org/wiki/6174_(number)

#### Instructions

Your task is to implement a binary search algorithm.

A binary search algorithm finds an item in a list by repeatedly splitting it in half, only keeping the half which contains the item we're looking for.
It allows us to quickly narrow down the possible locations of our item until we find it, or until we've eliminated all possible locations.

> **Caution:** Binary search only works when a list has been sorted.


The algorithm looks like this:

- Find the middle element of a _sorted_ list and compare it with the item we're looking for.
- If the middle element is our item, then we're done!
- If the middle element is greater than our item, we can eliminate that element and all the elements **after** it.
- If the middle element is less than our item, we can eliminate that element and all the elements **before** it.
- If every element of the list has been eliminated then the item is not in the list.
- Otherwise, repeat the process on the part of the list that has not been eliminated.

Here's an example:

Let's say we're looking for the number 23 in the following sorted list: `[4, 8, 12, 16, 23, 28, 32]`.

- We start by comparing 23 with the middle element, 16.
- Since 23 is greater than 16, we can eliminate the left half of the list, leaving us with `[23, 28, 32]`.
- We then compare 23 with the new middle element, 28.
- Since 23 is less than 28, we can eliminate the right half of the list: `[23]`.
- We've found our item.

答案：（编程题：编写程序实现上述要求；参考测试用例 11 个，见 code-practice/exercism-classic/binary-search/canonical-data.json）
知识点：数据结构与算法, 编程练习, 二分查找

## exercism-binary-search-tree 【Exercism 经典编程练习：Binary Search Tree】（主题：二叉搜索树）

#### Instructions

Insert and search for numbers in a binary tree.

When we need to represent sorted data, an array does not make a good data structure.

Say we have the array `[1, 3, 4, 5]`, and we add 2 to it so it becomes `[1, 3, 4, 5, 2]`.
Now we must sort the entire array again!
We can improve on this by realizing that we only need to make space for the new item `[1, nil, 3, 4, 5]`, and then adding the item in the space we added.
But this still requires us to shift many elements down by one.

Binary Search Trees, however, can operate on sorted data much more efficiently.

A binary search tree consists of a series of connected nodes.
Each node contains a piece of data (e.g. the number 3), a variable named `left`, and a variable named `right`.
The `left` and `right` variables point at `nil`, or other nodes.
Since these other nodes in turn have other nodes beneath them, we say that the left and right variables are pointing at subtrees.
All data in the left subtree is less than or equal to the current node's data, and all data in the right subtree is greater than the current node's data.

For example, if we had a node containing the data 4, and we added the data 2, our tree would look like this:

![A graph with root node 4 and a single child node 2.](https://assets.exercism.org/images/exercises/binary-search-tree/tree-4-2.svg)

```text
      4
     /
    2
```

If we then added 6, it would look like this:

![A graph with root node 4 and two child nodes 2 and 6.](https://assets.exercism.org/images/exercises/binary-search-tree/tree-4-2-6.svg)

```text
      4
     / \
    2   6
```

If we then added 3, it would look like this

![A graph with root node 4, two child nodes 2 and 6, and a grandchild node 3.](https://assets.exercism.org/images/exercises/binary-search-tree/tree-4-2-6-3.svg)

```text
       4
     /   \
    2     6
     \
      3
```

And if we then added 1, 5, and 7, it would look like this

![A graph with root node 4, two child nodes 2 and 6, and four grandchild nodes 1, 3, 5 and 7.](https://assets.exercism.org/images/exercises/binary-search-tree/tree-4-2-6-1-3-5-7.svg)

```text
          4
        /   \
       /     \
      2       6
     / \     / \
    1   3   5   7
```

#### Credit

The images were created by [habere-et-dispertire][habere-et-dispertire] using [PGF/TikZ][pgf-tikz] by Till Tantau.

[habere-et-dispertire]: https://exercism.org/profiles/habere-et-dispertire
[pgf-tikz]: https://en.wikipedia.org/wiki/PGF/TikZ

答案：（编程题：编写程序实现上述要求；参考测试用例 10 个，见 code-practice/exercism-classic/binary-search-tree/canonical-data.json）
知识点：数据结构与算法, 编程练习, 二叉搜索树

## exercism-satellite 【Exercism 经典编程练习：Satellite】（主题：二叉树遍历（前序+中序还原树））

#### Instructions

Imagine you need to transmit a binary tree to a satellite approaching Alpha Centauri and you have limited bandwidth.
Since the tree has no repeating items it can be uniquely represented by its [pre-order and in-order traversals][wiki].

Write the software for the satellite to rebuild the tree from the traversals.

A pre-order traversal reads the value of the current node before (hence "pre") reading the left subtree in pre-order.
Afterwards the right subtree is read in pre-order.

An in-order traversal reads the left subtree in-order then the current node and finally the right subtree in-order.
So in order from left to right.

For example the pre-order traversal of this tree is [a, i, x, f, r].
The in-order traversal of this tree is [i, a, f, x, r].

```text
  a
 / \
i   x
   / \
  f   r
```

Note: the first item in the pre-order traversal is always the root.

[wiki]: https://en.wikipedia.org/wiki/Tree_traversal

答案：（编程题：编写程序实现上述要求；参考测试用例 9 个，见 code-practice/exercism-classic/satellite/canonical-data.json）
知识点：数据结构与算法, 编程练习, 二叉树遍历（前序+中序还原树）

## exercism-zipper 【Exercism 经典编程练习：Zipper】（主题：树的函数式游标（Zipper））

#### Instructions

Creating a zipper for a binary tree.

[Zippers][zipper] are a purely functional way of navigating within a data structure and manipulating it.
They essentially contain a data structure and a pointer into that data structure (called the focus).

For example given a rose tree (where each node contains a value and a list of child nodes) a zipper might support these operations:

- `from_tree` (get a zipper out of a rose tree, the focus is on the root node)
- `to_tree` (get the rose tree out of the zipper)
- `value` (get the value of the focus node)
- `prev` (move the focus to the previous child of the same parent,
  returns a new zipper)
- `next` (move the focus to the next child of the same parent, returns a
  new zipper)
- `up` (move the focus to the parent, returns a new zipper)
- `set_value` (set the value of the focus node, returns a new zipper)
- `insert_before` (insert a new subtree before the focus node, it
  becomes the `prev` of the focus node, returns a new zipper)
- `insert_after` (insert a new subtree after the focus node, it becomes
  the `next` of the focus node, returns a new zipper)
- `delete` (removes the focus node and all subtrees, focus moves to the
  `next` node if possible otherwise to the `prev` node if possible,
  otherwise to the parent node, returns a new zipper)

[zipper]: https://en.wikipedia.org/wiki/Zipper_%28data_structure%29

答案：（编程题：编写程序实现上述要求；参考测试用例 14 个，见 code-practice/exercism-classic/zipper/canonical-data.json）
知识点：数据结构与算法, 编程练习, 树的函数式游标（Zipper）

## exercism-circular-buffer 【Exercism 经典编程练习：Circular Buffer】（主题：循环队列 / 环形缓冲区）

#### Instructions

A circular buffer, cyclic buffer or ring buffer is a data structure that uses a single, fixed-size buffer as if it were connected end-to-end.

A circular buffer first starts empty and of some predefined length.
For example, this is a 7-element buffer:

```text
[ ][ ][ ][ ][ ][ ][ ]
```

Assume that a 1 is written into the middle of the buffer (exact starting location does not matter in a circular buffer):

```text
[ ][ ][ ][1][ ][ ][ ]
```

Then assume that two more elements are added — 2 & 3 — which get appended after the 1:

```text
[ ][ ][ ][1][2][3][ ]
```

If two elements are then removed from the buffer, the oldest values inside the buffer are removed.
The two elements removed, in this case, are 1 & 2, leaving the buffer with just a 3:

```text
[ ][ ][ ][ ][ ][3][ ]
```

If the buffer has 7 elements then it is completely full:

```text
[5][6][7][8][9][3][4]
```

When the buffer is full an error will be raised, alerting the client that further writes are blocked until a slot becomes free.

When the buffer is full, the client can opt to overwrite the oldest data with a forced write.
In this case, two more elements — A & B — are added and they overwrite the 3 & 4:

```text
[5][6][7][8][9][A][B]
```

3 & 4 have been replaced by A & B making 5 now the oldest data in the buffer.
Finally, if two elements are removed then what would be returned is 5 & 6 yielding the buffer:

```text
[ ][ ][7][8][9][A][B]
```

Because there is space available, if the client again uses overwrite to store C & D then the space where 5 & 6 were stored previously will be used not the location of 7 & 8.
7 is still the oldest element and the buffer is once again full.

```text
[C][D][7][8][9][A][B]
```

答案：（编程题：编写程序实现上述要求；参考测试用例 14 个，见 code-practice/exercism-classic/circular-buffer/canonical-data.json）
知识点：数据结构与算法, 编程练习, 循环队列 / 环形缓冲区

## exercism-matrix 【Exercism 经典编程练习：Matrix】（主题：二维数组（矩阵行列读取））

#### Instructions

Given a string representing a matrix of numbers, return the rows and columns of that matrix.

So given a string with embedded newlines like:

```text
9 8 7
5 3 2
6 6 7
```

representing this matrix:

```text
    1  2  3
  |---------
1 | 9  8  7
2 | 5  3  2
3 | 6  6  7
```

your code should be able to spit out:

- A list of the rows, reading each row left-to-right while moving top-to-bottom across the rows,
- A list of the columns, reading each column top-to-bottom while moving from left-to-right.

The rows for our example matrix:

- 9, 8, 7
- 5, 3, 2
- 6, 6, 7

And its columns:

- 9, 5, 6
- 8, 3, 6
- 7, 2, 7

答案：（编程题：编写程序实现上述要求；参考测试用例 8 个，见 code-practice/exercism-classic/matrix/canonical-data.json）
知识点：数据结构与算法, 编程练习, 二维数组（矩阵行列读取）

## exercism-spiral-matrix 【Exercism 经典编程练习：Spiral Matrix】（主题：二维数组（螺旋填充））

#### Introduction

In a small village near an ancient forest, there was a legend of a hidden treasure buried deep within the woods.
Despite numerous attempts, no one had ever succeeded in finding it.
This was about to change, however, thanks to a young explorer named Elara.
She had discovered an old document containing instructions on how to locate the treasure.
Using these instructions, Elara was able to draw a map that revealed the path to the treasure.

To her surprise, the path followed a peculiar clockwise spiral.
It was no wonder no one had been able to find the treasure before!
With the map in hand, Elara embarks on her journey to uncover the hidden treasure.

#### Instructions

Your task is to return a square matrix of a given size.

The matrix should be filled with natural numbers, starting from 1 in the top-left corner, increasing in an inward, clockwise spiral order, like these examples:

#### Examples

#### Spiral matrix of size 3

```text
1 2 3
8 9 4
7 6 5
```

#### Spiral matrix of size 4

```text
 1  2  3 4
12 13 14 5
11 16 15 6
10  9  8 7
```

答案：（编程题：编写程序实现上述要求；参考测试用例 6 个，见 code-practice/exercism-classic/spiral-matrix/canonical-data.json）
知识点：数据结构与算法, 编程练习, 二维数组（螺旋填充）

## exercism-sublist 【Exercism 经典编程练习：Sublist】（主题：列表比较（子列表判定））

#### Instructions

Given any two lists `A` and `B`, determine if:

- List `A` is equal to list `B`; or
- List `A` contains list `B` (`A` is a superlist of `B`); or
- List `A` is contained by list `B` (`A` is a sublist of `B`); or
- None of the above is true, thus lists `A` and `B` are unequal

Specifically, list `A` is equal to list `B` if both lists have the same values in the same order.
List `A` is a superlist of `B` if `A` contains a contiguous sub-sequence of values equal to `B`.
List `A` is a sublist of `B` if `B` contains a contiguous sub-sequence of values equal to `A`.

Examples:

- If `A = []` and `B = []` (both lists are empty), then `A` and `B` are equal
- If `A = [1, 2, 3]` and `B = []`, then `A` is a superlist of `B`
- If `A = []` and `B = [1, 2, 3]`, then `A` is a sublist of `B`
- If `A = [1, 2, 3]` and `B = [1, 2, 3, 4, 5]`, then `A` is a sublist of `B`
- If `A = [3, 4, 5]` and `B = [1, 2, 3, 4, 5]`, then `A` is a sublist of `B`
- If `A = [3, 4]` and `B = [1, 2, 3, 4, 5]`, then `A` is a sublist of `B`
- If `A = [1, 2, 3]` and `B = [1, 2, 3]`, then `A` and `B` are equal
- If `A = [1, 2, 3, 4, 5]` and `B = [2, 3, 4]`, then `A` is a superlist of `B`
- If `A = [1, 2, 4]` and `B = [1, 2, 3, 4, 5]`, then `A` and `B` are unequal
- If `A = [1, 2, 3]` and `B = [1, 3, 2]`, then `A` and `B` are unequal

答案：（编程题：编写程序实现上述要求；参考测试用例 18 个，见 code-practice/exercism-classic/sublist/canonical-data.json）
知识点：数据结构与算法, 编程练习, 列表比较（子列表判定）

## exercism-pascals-triangle 【Exercism 经典编程练习：Pascal's Triangle】（主题：杨辉三角 / 递推）

#### Introduction

With the weather being great, you're not looking forward to spending an hour in a classroom.
Annoyed, you enter the classroom, where you notice a strangely satisfying triangle shape on the blackboard.
Whilst waiting for your math teacher to arrive, you can't help but notice some patterns in the triangle: the outer values are all ones, each subsequent row has one more value than its previous row and the triangle is symmetrical.
Weird!

Not long after you sit down, your teacher enters the room and explains that this triangle is the famous [Pascal's triangle][wikipedia].

Over the next hour, your teacher reveals some amazing things hidden in this triangle:

- It can be used to compute how many ways you can pick K elements from N values.
- It contains the Fibonacci sequence.
- If you color odd and even numbers differently, you get a beautiful pattern called the [Sierpiński triangle][wikipedia-sierpinski-triangle].

The teacher implores you and your classmates to look up other uses, and assures you that there are lots more!
At that moment, the school bell rings.
You realize that for the past hour, you were completely absorbed in learning about Pascal's triangle.
You quickly grab your laptop from your bag and go outside, ready to enjoy both the sunshine _and_ the wonders of Pascal's triangle.

[wikipedia]: https://en.wikipedia.org/wiki/Pascal%27s_triangle
[wikipedia-sierpinski-triangle]: https://en.wikipedia.org/wiki/Sierpi%C5%84ski_triangle

#### Instructions

Your task is to output the first N rows of Pascal's triangle.

[Pascal's triangle][wikipedia] is a triangular array of positive integers.

In Pascal's triangle, the number of values in a row is equal to its row number (which starts at one).
Therefore, the first row has one value, the second row has two values, and so on.

The first (topmost) row has a single value: `1`.
Subsequent rows' values are computed by adding the numbers directly to the right and left of the current position in the previous row.

If the previous row does _not_ have a value to the left or right of the current position (which only happens for the leftmost and rightmost positions), treat that position's value as zero (effectively "ignoring" it in the summation).

#### Example

Let's look at the first 5 rows of Pascal's Triangle:

```text
    1
   1 1
  1 2 1
 1 3 3 1
1 4 6 4 1
```

The topmost row has one value, which is `1`.

The leftmost and rightmost values have only one preceding position to consider, which is the position to its right respectively to its left.
With the topmost value being `1`, it follows from this that all the leftmost and rightmost values are also `1`.

The other values all have two positions to consider.
For example, the fifth row's (`1 4 6 4 1`) middle value is `6`, as the values to its left and right in the preceding row are `3` and `3`.

[wikipedia]: https://en.wikipedia.org/wiki/Pascal%27s_triangle

答案：（编程题：编写程序实现上述要求；参考测试用例 8 个，见 code-practice/exercism-classic/pascals-triangle/canonical-data.json）
知识点：数据结构与算法, 编程练习, 杨辉三角 / 递推

## exercism-knapsack 【Exercism 经典编程练习：Knapsack】（主题：动态规划（0/1 背包））

#### Introduction

Lhakpa is a [Sherpa][sherpa] mountain guide and porter.
After months of careful planning, the expedition Lhakpa works for is about to leave.
She will be paid the value she carried to the base camp.

In front of her are many items, each with a value and weight.
Lhakpa would gladly take all of the items, but her knapsack can only hold so much weight.

[sherpa]: https://en.wikipedia.org/wiki/Sherpa_people#Mountaineering

#### Instructions

Your task is to determine which items to take so that the total value of her selection is maximized, taking into account the knapsack's carrying capacity.

Items will be represented as a list of items.
Each item will have a weight and value.
All values given will be strictly positive.
Lhakpa can take only one of each item.

For example:

```text
Items: [
  { "weight": 5, "value": 10 },
  { "weight": 4, "value": 40 },
  { "weight": 6, "value": 30 },
  { "weight": 4, "value": 50 }
]

Knapsack Maximum Weight: 10
```

For the above, the first item has weight 5 and value 10, the second item has weight 4 and value 40, and so on.
In this example, Lhakpa should take the second and fourth item to maximize her value, which, in this case, is 90.
She cannot get more than 90 as her knapsack has a weight limit of 10.

答案：（编程题：编写程序实现上述要求；参考测试用例 8 个，见 code-practice/exercism-classic/knapsack/canonical-data.json）
知识点：数据结构与算法, 编程练习, 动态规划（0/1 背包）

## exercism-change 【Exercism 经典编程练习：Change】（主题：动态规划（找零））

#### Introduction

In the mystical village of Coinholt, you stand behind the counter of your bakery, arranging a fresh batch of pastries.
The door creaks open, and in walks Denara, a skilled merchant with a keen eye for quality goods.
After a quick meal, she slides a shimmering coin across the counter, representing a value of 100 units.

You smile, taking the coin, and glance at the total cost of the meal: 88 units.
That means you need to return 12 units in change.

Denara holds out her hand expectantly.
"Just give me the fewest coins," she says with a smile.
"My pouch is already full, and I don't want to risk losing them on the road."

You know you have a few options.
"We have Lumis (worth 10 units), Viras (worth 5 units), and Zenth (worth 2 units) available for change."

You quickly calculate the possibilities in your head:

- one Lumis (1 × 10 units) + one Zenth (1 × 2 units) = 2 coins total
- two Viras (2 × 5 units) + one Zenth (1 × 2 units) = 3 coins total
- six Zenth (6 × 2 units) = 6 coins total

"The best choice is two coins: one Lumis and one Zenth," you say, handing her the change.

Denara smiles, clearly impressed.
"As always, you've got it right."

#### Instructions

Determine the fewest number of coins to give a customer so that the sum of their values equals the correct amount of change.

#### Examples

- An amount of 15 with available coin values [1, 5, 10, 25, 100] should return one coin of value 5 and one coin of value 10, or [5, 10].
- An amount of 40 with available coin values [1, 5, 10, 25, 100] should return one coin of value 5, one coin of value 10, and one coin of value 25, or [5, 10, 25].

答案：（编程题：编写程序实现上述要求；参考测试用例 13 个，见 code-practice/exercism-classic/change/canonical-data.json）
知识点：数据结构与算法, 编程练习, 动态规划（找零）

## exercism-word-count 【Exercism 经典编程练习：Word Count】（主题：字符串 / 哈希计数）

#### Introduction

You teach English as a foreign language to high school students.

You've decided to base your entire curriculum on TV shows.
You need to analyze which words are used, and how often they're repeated.

This will let you choose the simplest shows to start with, and to gradually increase the difficulty as time passes.

#### Instructions

Your task is to count how many times each word occurs in a subtitle of a drama.

The subtitles from these dramas use only ASCII characters.

The characters often speak in casual English, using contractions like _they're_ or _it's_.
Though these contractions come from two words (e.g. _we are_), the contraction (_we're_) is considered a single word.

Words can be separated by any form of punctuation (e.g. ":", "!", or "?") or whitespace (e.g. "\t", "\n", or " ").
The only punctuation that does not separate words is the apostrophe in contractions.

Numbers are considered words.
If the subtitles say _It costs 100 dollars._ then _100_ will be its own word.

Words are case insensitive.
For example, the word _you_ occurs three times in the following sentence:

> You come back, you hear me? DO YOU HEAR ME?

The ordering of the word counts in the results doesn't matter.

Here's an example that incorporates several of the elements discussed above:

- simple words
- contractions
- numbers
- case insensitive words
- punctuation (including apostrophes) to separate words
- different forms of whitespace to separate words

`"That's the password: 'PASSWORD 123'!", cried the Special Agent.\nSo I fled.`

The mapping for this subtitle would be:

```text
123: 1
agent: 1
cried: 1
fled: 1
i: 1
password: 2
so: 1
special: 1
that's: 1
the: 2
```

答案：（编程题：编写程序实现上述要求；参考测试用例 15 个，见 code-practice/exercism-classic/word-count/canonical-data.json）
知识点：数据结构与算法, 编程练习, 字符串 / 哈希计数

## exercism-run-length-encoding 【Exercism 经典编程练习：Run-Length Encoding】（主题：字符串压缩（游程编码））

#### Instructions

Implement run-length encoding and decoding.

Run-length encoding (RLE) is a simple form of data compression, where runs (consecutive data elements) are replaced by just one data value and count.

For example we can represent the original 53 characters with only 13.

```text
"WWWWWWWWWWWWBWWWWWWWWWWWWBBBWWWWWWWWWWWWWWWWWWWWWWWWB"  ->  "12WB12W3B24WB"
```

RLE allows the original data to be perfectly reconstructed from the compressed data, which makes it a lossless data compression.

```text
"AABCCCDEEEE"  ->  "2AB3CD4E"  ->  "AABCCCDEEEE"
```

For simplicity, you can assume that the unencoded string will only contain the letters A through Z (either lower or upper case) and whitespace.
This way data to be encoded will never contain any numbers and numbers inside data to be decoded always represent the count for the following character.

答案：（编程题：编写程序实现上述要求；参考测试用例 13 个，见 code-practice/exercism-classic/run-length-encoding/canonical-data.json）
知识点：数据结构与算法, 编程练习, 字符串压缩（游程编码）

## exercism-luhn 【Exercism 经典编程练习：Luhn】（主题：校验算法（Luhn））

#### Introduction

At the Global Verification Authority, you've just been entrusted with a critical assignment.
Across the city, from online purchases to secure logins, countless operations rely on the accuracy of numerical identifiers like credit card numbers, bank account numbers, transaction codes, and tracking IDs.
The Luhn algorithm is a simple checksum formula used to help identify mistyped numbers.

A batch of identifiers has just arrived on your desk.
All of them must pass the Luhn test to ensure they're legitimate.
If any fail, they'll be flagged as invalid, preventing mistakes such as incorrect transactions or failed account verifications.

Can you ensure this is done right? The integrity of many services depends on you.

#### Instructions

Determine whether a number is valid according to the [Luhn formula][luhn].

The number will be provided as a string.

#### Validating a number

Strings of length 1 or less are not valid.
Spaces are allowed in the input, but they should be stripped before checking.
All other non-digit characters are disallowed.

#### Examples

#### Valid credit card number

The number to be checked is `4539 3195 0343 6467`.

The first step of the Luhn algorithm is to start at the end of the number and double every second digit, beginning with the second digit from the right and moving left.

```text
4539 3195 0343 6467
↑ ↑  ↑ ↑  ↑ ↑  ↑ ↑  (double these)
```

If the result of doubling a digit is greater than 9, we subtract 9 from that result.
We end up with:

```text
8569 6195 0383 3437
```

Finally, we sum all digits.
If the sum is evenly divisible by 10, the original number is valid.

```text
8 + 5 + 6 + 9 + 6 + 1 + 9 + 5 + 0 + 3 + 8 + 3 + 3 + 4 + 3 + 7 = 80
```

80 is evenly divisible by 10, so number `4539 3195 0343 6467` is valid!

#### Invalid Canadian SIN

The number to be checked is `066 123 478`.

We start at the end of the number and double every second digit, beginning with the second digit from the right and moving left.

```text
066 123 478
 ↑  ↑ ↑  ↑  (double these)
```

If the result of doubling a digit is greater than 9, we subtract 9 from that result.
We end up with:

```text
036 226 458
```

We sum the digits:

```text
0 + 3 + 6 + 2 + 2 + 6 + 4 + 5 + 8 = 36
```

36 is not evenly divisible by 10, so number `066 123 478` is not valid!

[luhn]: https://en.wikipedia.org/wiki/Luhn_algorithm

答案：（编程题：编写程序实现上述要求；参考测试用例 22 个，见 code-practice/exercism-classic/luhn/canonical-data.json）
知识点：数据结构与算法, 编程练习, 校验算法（Luhn）

