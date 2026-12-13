# 数电经典题型：Kuphaldt Socratic 数字电路练习（155 题，英文原题，带答案与备注）

> 来源：Kuphaldt《Socratic Electronics》数字电路练习（Tony R. Kuphaldt，CC BY 1.0），https://www.ibiblio.org/kuphaldt/socratic/socratic.html。CC BY 1.0：可复制、修改、再分发（含商用），需署名。
> 题型覆盖：数制转换、逻辑门与真值表、布尔代数化简与德摩根定律、与非/或非万能门、传输延迟、锁存器与触发器（S-R/D/J-K）、时序图、同步/异步计数器、计数器级联、约翰逊计数器。
> 原题为开放式问答题（qtype=short），答案多为填好的真值表、时序图或文字说明；配图在 figures/（由原 EPS 渲染为 PNG）。

## kup-01195（二进制与数制）

The numeration system we use in our daily lives is called *base ten*, also called *decimal* or *denary*.  What, exactly, does "base ten" mean?

Given the following base-ten number, identify which digits occupy the "one's place," "ten's place," "hundred's place," and "thousand's place," respectively:

$$5,183$$

答案："Base ten" means that numbers are represented by combinations of symbols (ciphers), of which there are only ten (0, 1, 2, 3, 4, 5, 6, 7, 8, and 9).

Analyzing the number 5,183:

- One's place: **3**

- Ten's place: **8**

- Hundred's place: **1**

- Thousand's place: **5**
解析：The "base" of our numeration system is something people usually don't think much about -- it is simply taken for granted.  The purpose of this question is to help students realize what numerical symbols actually mean, in preparation for understanding other systems of numeration.
知识点：数字电路, 二进制与数制, Base-10 numeration system, Place weighting, base-10 numeration system

## kup-01196（二进制与数制）

Observe the following sequence of numbers:

00

01

02

03

04

05

06

07

08

09

10

11

12

13

14

15

16

17

18

19

20

21

.

.

.

What pattern(s) do you notice in the digits, as we count upward from 0 to 21 (and beyond)?  This may seem like a very simplistic question (and it is!), but it is important to recognize any inherent patterns so that you may understand counting sequences in numeration systems with bases other than ten.

答案：Note the repeating sequence of digits in the one's place, and the developing pattern of incrementation in the ten's place.  How many numbers may be counted without repeating digits in the one's place?
解析：Some students will think this question to be ridiculously simple, but there are some important lessons to be learned here.  The greatest problem students face while learning binary, octal, and hexadecimal numeration systems is the overpowering familiarity with base-ten numeration.  We are *so* accustomed to base-ten that we don't bother to recognize its basic properties, and typically believe that this is the only way numbers may be written!
知识点：数字电路, 二进制与数制

## kup-01197（二进制与数制）

The ancient Mayans used a *vigesimal*, or base-twenty, numeration system in their mathematics.  Each "digit" was a actually a composite of dots and/or lines, as such:

![figure](figures/01197x01.png)

To represent numbers larger than twenty, the Mayans combined multiple "digits" the same way we do to represent numbers larger than ten.  For example:

![figure](figures/01197x02.png)

Based on the examples shown above, determine the place-weighting of each "digit" in the vigesimal numeration system.  For example, in our denary, or base-ten, system, we have a one's place, a ten's place, a hundred's place, and so on, each successive "place" having ten times the "weight" of the place before it.  What are the values of the respective "places" in the Mayan system?

Also, determine the values of these Mayan numbers:

![figure](figures/01197x03.png)

答案：Place weights: one's, twenty's, four hundred's, eight thousand's, . . .

![figure](figures/01197x04.png)
解析：Although no one counts in "Mayan" anymore, this question is still relevant because it gets students thinking outside their accustomed numeration system.  Also, it has some cultural value, showing them that not everyone in the world counts the same way they do!
知识点：数字电路, 二进制与数制, Base-20 numeration system, Place weighting, base-20 numeration system

## kup-01198（二进制与数制）

Digital computers use a numeration system with a base of *two*, rather than a base of *ten* as we are accustomed to using.  It is much easier to engineer circuitry that counts in "binary" than it is to design circuits that count in any other base system.  Based on what you know of numeration systems, answer the following questions:

- How many different symbols (ciphers) are there in the binary numeration system?

- What are the different place-weight values in the binary system?

- How would you represent the number "seventeen" in binary?

- In our base-ten (denary) numeration system, each character is called a "digit."  What is each character called in the binary numeration system?

答案：There are only two valid ciphers in the binary system: 0 and 1.  Each successive place carries twice the "weight" of the one before it.  Seventeen = 10001 (in binary).  Each character in the binary system is called a "bit" rather than a "digit".
解析：Ask your students to hypothesize why binary is used in digital circuitry rather than base-ten (denary) numeration.  I've revealed that it's easier to build circuits representing quantities in binary than any other numerical base, but why?
知识点：数字电路, 二进制与数制, Base-2 numeration system, Place weighting, base-2 numeration system

## kup-01199（二进制与数制）

If a digital meter display has four digits, it can represent any number from 0000 to 9999.  This constitutes ten thousand unique numbers representable by the display.  How many unique numbers could be represented by five digits?  By six digits?

If an ancient Mayan ledger had spaces for writing numbers with three "digits" each, how many unique numbers could be represented in each space?  What if the spaces were expanded to hold four "digits" each?

If a digital circuit has four *bits*, how many unique binary numbers can it represent?  If we expanded its capabilities to eight bits, how many unique numbers could be represented by the circuit?

After answering these questions, do you see any mathematical pattern relating the number of "places" in a numeration system and the number of unique quantities that may be represented, given the "base" value ("radix") of the numeration system?  Write a mathematical expression that solves for the number of unique quantities representable, given the "base" of the system and the number of "places".

答案：Five denary digits: one hundred thousand unique numbers.  Six denary digits: one million unique numbers.

Three vigesimal "digits": eight thousand unique numbers.  Four vigesimal "digits": one hundred sixty thousand unique numbers.

Four binary bits: sixteen unique numbers.  Eight binary bits: two hundred fifty six unique numbers.

$$\hbox{Unique numbers } = b^n$$

Where,

$b =$ Radix of numeration system.

$n =$ Number of "places" given.
解析：Ask your students which numeration system of the three given is more efficient in representing quantities with the smallest number of places.  Then, ask them to explain *why* this is.
知识点：数字电路, 二进制与数制, Maximum count, any numeration system

## kup-01200（二进制与数制）

What is the largest number that can be counted to, in a base-ten system with six digits?  How about in a base-twenty (vigesimal) system with four places?  How about in a base-two (binary) system with ten bits?

答案：$999999_{10}$ = Nine hundred ninety nine thousand, nine hundred ninety nine.

![figure](figures/01200x01.png)

$1111111111_2$ = one thousand twenty three.
解析：Ask your students to explain why subscripts are desirable when writing numbers in binary, or in any other "base" numeration system for that matter.
知识点：数字电路, 二进制与数制, Maximum count, any numeration system

## kup-01201（二进制与数制）

The circuit shown in this diagram is used to transmit a numerical value from one location to another, by means of switches and lights:

![figure](figures/01201x01.png)

Given the switches and lights shown, any whole number between 0 and 999 may be transmitted from the switch location to the light location.

In fact, the arrangement shown here is not too different from an obsolete design of electronic base-ten indicators known as *Nixie tube* displays, where each digit was represented by a neon-filled glass tube in which one of ten distinct electrodes (each in the shape of a digit, 0-9) could be energized, providing glowing numerals for a person to view.

However, the system shown in the above diagram is somewhat wasteful of wiring.  If we were to use the same thirty-one conductor cable, we could represent a much broader range of numbers if each conductor represented a distinct binary bit, and we used binary rather than base-ten for the numeration system:

![figure](figures/01201x02.png)

How many unique numbers are representable in this simple communications system?  Also, what is the greatest individual number which may be sent from the "Sender" location to the "Receiver" location?

答案：In this system, with a "width" of 30 bits, we are able to represent one billion, seventy three million, seven hundred forty one thousand, eight hundred twenty four unique numbers.  The greatest individual number which may be communicated is one less than this total.
解析：The purpose of this question is to allow students to consider an electric circuit that communicates digital quantities from one location to another, rather than abstractly discuss numeration systems.  It also provides a more practical context in which to understand maximum count in a numeration system.
知识点：数字电路, 二进制与数制, Nixie tube, Maximum count, binary

## kup-01202（二进制与数制）

Convert the following numbers from binary (base-two) to decimal (base-ten):

- $10_2$ =

- $1010_2$ =

- $10011_2$ =

- $11100_2$ =

- $10111_2$ =

- $101011_2$ =

- $11100110_2$ =

- $10001101011_2$ =

Describe a general, step-by-step procedure for converting binary numbers into decimal numbers.

答案：- $10_2$ = $2_{10}$

- $1010_2$ = $10_{10}$

- $10011_2$ = $19_{10}$

- $11100_2$ =  $28_{10}$

- $10111_2$ =  $23_{10}$

- $101011_2$ =  $43_{10}$

- $11100110_2$ = $230_{10}$

- $10001101011_2$ = $1131_{10}$
解析：The most important part of this question, of course, is the *method* of translating binary into decimal.  Don't tell your students how to do this, as there are plenty of good references to be found on the procedure.  If a student cannot research and understand how to convert binary into decimal without your help, they aren't trying hard enough!
知识点：数字电路, 二进制与数制, Conversion, numeration base, Conversion, binary to decimal, Binary to decimal conversion

## kup-01203（二进制与数制）

Explain why binary is a natural numeration system for expressing numbers in electronic circuits.  Why not decimal or some other base of numeration?

How do you suspect binary numbers may be *stored* in electronic systems, for future retrieval?  What advantages are there to the use of binary numeration in storage systems?

答案：The two states of an on/off circuit are equivalent to 0 and 1 ciphers in binary.  Any medium in which on/off states may be physically represented is applicable to storing binary numbers.  Optical disks (CD-ROM, DVD) are an excellent example of this, with laser-burned "pits" representing binary bits.
解析：Ask your students to think of different media or physical quantities which may represent binary information, especially those related to electric/electronic circuits.
知识点：数字电路, 二进制与数制

## kup-01204（二进制与数制）

Convert the following numbers from decimal (base-ten) to binary (base-two):

- $7_{10}$ =

- $10_{10}$ =

- $19_{10}$ =

- $250_{10}$ =

- $511_{10}$ =

- $824_{10}$ =

- $1044_{10}$ =

- $9241_{10}$ =

Describe a general, step-by-step procedure for converting decimal numbers into binary numbers.

答案：- $7_{10}$ = $111_2$

- $10_{10}$ = $1010_2$

- $19_{10}$ = $10011_2$

- $250_{10}$ = $11111010_2$

- $511_{10}$ = $111111111_2$

- $824_{10}$ = $1100111000_2$

- $1044_{10}$ = $10000010100_2$

- $9241_{10}$ = $10010000011001_2$
解析：The most important part of this question, of course, is the *method* of translating decimal into binary.  Don't tell your students how to do this, as there are plenty of good references to be found on the procedure.  If a student cannot research and understand how to convert decimal into binary without your help, they aren't trying hard enough!
知识点：数字电路, 二进制与数制, Conversion, numeration base, Conversion, decimal to binary, Decimal to binary conversion

## kup-01206（二进制与数制）

A numeration system often used as a "shorthand" way of writing large binary numbers is the *hexadecimal*, or base-sixteen, system.

Based on what you know of place-weighted numeration systems, describe how many valid ciphers exist in the hexadecimal system, and the respective "weights" of each place in a hexadecimal number.

Also, perform the following conversions:

- $35_{16}$ into decimal:

- $34_{10}$ into hexadecimal:

- $11100010_{2}$ into hexadecimal:

- $93_{16}$ into binary:

答案：There are sixteen valid ciphers in the hexadecimal system (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, A, B, C, D, E, and F), with each successive place carrying sixteen times the "weight" of the place before it.

- $35_{16}$ into decimal: $53_{10}$

- $34_{10}$ into hexadecimal: $22_{16}$

- $11100010_{2}$ into hexadecimal: E2$_{16}$

- $93_{16}$ into binary: $10010011_2$

Follow-up question: why is hexadecimal considered a "shorthand" notation for binary numbers?
解析：There are many references from which students may learn to perform these conversions.  You assistance should be minimal, as these procedures are simple to comprehend and easy to find.
知识点：数字电路, 二进制与数制, Conversion, numeration base

## kup-01207（二进制与数制）

Complete this table, performing all necessary conversions between numeration systems:

![figure](figures/01207x01.png)

答案：![figure](figures/01207x02.png)
解析：Lots of conversions to do here!  I particularly like the "table" format shown here for practicing numeration system conversions, because it compresses a lot of practice into a small space on paper, and also because it allows students to use different methods of conversion.  For example, in converting a decimal number to the other forms, a student might choose to convert first to binary, then from binary to octal and hex.  Or, alternatively, a student may choose to convert from decimal into hex, then from hex into binary, then from binary to octal, the last two conversions being especially easy.
知识点：数字电路, 二进制与数制, Conversion, numeration base

## kup-01208（二进制与数制）

When representing non-whole numbers, we extend the "places" of our decimal numeration system past the right of the decimal point, like this:

![figure](figures/01208x01.png)

How do you suppose we represent non-whole numbers in a numeration system with a base (or "radix") other than ten?  In the following examples, write the place-weight values underneath each place, and then determine the decimal equivalent of each example number:

$$

![figure](figures/01208x02.png)

![figure](figures/01208x03.png)

![figure](figures/01208x04.png)

$$

答案：$$

![figure](figures/01208x05.png)

![figure](figures/01208x06.png)

![figure](figures/01208x07.png)

$$
解析：Many students will not realize initially that it is possible to represent non-whole numbers in binary, octal, or hexadecimal.  Really, though, the concept is identical to the representation of non-whole numbers in decimal form.  The ability of your students to grasp non-whole numbers in these other numeration systems indicates their grasp of place-weighted systems in general.  If a student truly comprehends how place-weighting works, they will have no trouble understanding digits to the left *or* the right of the radix point in any numeration system.  If a student does not understand how digits to the right of the decimal point are interpreted in other numeration systems, then they need to spend more time reviewing what decimal numbers mean.

It's not that the concept is so hard to understand, so much as it is our familiarity with the decimal (base-ten) numeration system.  We grow so accustomed to one way of representing numbers that we don't realize what the symbols actually *mean*, or that there may be alternative methods of representing quantities.
知识点：数字电路, 二进制与数制, Place-weights, numeration

## kup-01209（二进制与数制）

Convert the following numbers (all between the values of 0 and 1) into decimal form:

- 0.001$_2$ =

- 0.101$_2$ =

- 0.10111$_2$ =

- 0.005$_8$ =

- 0.347$_8$ =

- 0.34071$_8$ =

- 0.00C$_{16}$ =

- 0.A2F$_{16}$ =

- 0.A2F09$_{16}$ =

答案：- 0.001$_2$ = 0.125$_{10}$

- 0.101$_2$ = 0.625$_{10}$

- 0.10111$_2$ = 0.71875$_{10}$

- 0.005$_8$ = 0.009765625$_{10}$

- 0.347$_8$ = 0.451171875$_{10}$

- 0.34071$_8$ = 0.439239502$_{10}$

- 0.00C$_{16}$ = 0.002929688$_{10}$

- 0.A2F$_{16}$ = 0.636474609$_{10}$

- 0.A2F09$_{16}$ = 0.636483192$_{10}$
解析：Ask your students to explain the method of conversion used in each case.  It is rather simple, but important to understand nonetheless.  Ask your students how this method compares with the conversion of whole-number values into decimal form.
知识点：数字电路, 二进制与数制, Conversion, numeration base

## kup-01210（二进制与数制）

Complete this table, performing all necessary conversions between numeration systems.  Truncate all answers to three characters past the point:

![figure](figures/01210x01.png)

答案：![figure](figures/01210x02.png)
解析：Lots of conversions to do here!  I particularly like the "table" format shown here for practicing numeration system conversions, because it compresses a lot of practice into a small space on paper, and also because it allows students to use different methods of conversion.  For example, in converting a decimal number to the other forms, a student might choose to convert first to binary, then from binary to octal and hex.  Or, alternatively, a student may choose to convert from decimal into hex, then from hex into binary, then from binary to octal, the last two conversions being especially easy.
知识点：数字电路, 二进制与数制, Conversion, numeration base

## kup-01223（二进制与数制）

In digital computer systems, binary numbers are often represented by a fixed number of bits, such as 8, or 16, or 32.  Such bit groupings are often given special names, because they are so common in digital systems:

- byte

- nybble

- word

How many binary bits is represented by each of the above terms?

And, for those looking for more challenge, try defining these terms:

- nickle

- deckle

- chawmp

- playte

- dynner

答案：- byte = 8 bits

- nybble = 4 bits

- word = *depends on the system*

The term "word," is often used to represent 16 bits, but it really depends on the particular system being spoken of.  A binary "word" is more accurately defined as the default width of a binary bit grouping in a digital system.

Follow-up question: what binary grouping corresponds to a single hexadecimal character?
解析：Definitions taken from *The New Hacker's Dictionary*, available on internet terminals everywhere.
知识点：数字电路, 二进制与数制, Bit, defined, Nybble, defined, Byte, defined

## kup-01228（二进制与数制）

How many binary bits are needed to count up to the number one million three hundred thousand seven hundred sixty two?  Try to answer this question without converting this quantity into binary form, and then explain the mathematical procedure!

答案：Twenty one bits.

Hint: the answer consists in solving this equation:

$$1300762 = 2^n$$

Where,

$n =$ The number of binary bits necessary to count up to 1,300,762.
解析：This question is a test of whether or not students know how to algebraically solve for variable exponents.  I'm not going to suggest how this is done (lest I rob a student of the learning experience that comes from researching the answer on their own), but I will say that it is a *very* useful algebraic technique, once mastered.

If students still haven't found a solution after doing their research, suggest they try to solve a simpler problem:

How many *decimal digits* are needed to count up to the number one million three hundred thousand seven hundred sixty two?

This question is trivial to answer (7 decimal digits), since we're all familiar with decimal numeration.  However, the real learning takes place when students write a mathematical expression for solving this problem, similar to the one written in the answer for the binary problem.  Once they have that expression written, ask them what algebraic techniques could be used to solve for the exponent's value.
知识点：数字电路, 二进制与数制, Maximum count, binary

## kup-01249（逻辑门与真值表）

Identify each of these logic gates by name, and complete their respective truth tables:

![figure](figures/01249x01.png)

答案：![figure](figures/01249x02.png)
解析：In order to familiarize students with the standard logic gate types, I like to given them practice with identification and truth tables each day.  Students need to be able to recognize these logic gate types at a glance, or else they will have difficulty analyzing circuits that use them.
知识点：数字电路, 逻辑门与真值表, Logic gate symbol identification, Truth tables for different gate types

## kup-01286（二进制与数制）

A numeration system often used as a "shorthand" way of writing large binary numbers is the *octal*, or base-eight, system.

Based on what you know of place-weighted numeration systems, describe how many valid ciphers exist in the octal system, and the respective "weights" of each place in an octal number.

Also, perform the following conversions:

- $35_{8}$ into decimal:

- $16_{10}$ into octal:

- $110010_{2}$ into octal:

- $51_{8}$ into binary:

答案：There are only eight valid ciphers in the octal system (0, 1, 2, 3, 4, 5, 6, and 7), with each successive place carrying eight times the "weight" of the place before it.

- $35_{8}$ into decimal: $29_{10}$

- $16_{10}$ into octal: $20_{8}$

- $110010_{2}$ into octal: $62_{8}$

- $51_{8}$ into binary: $101001_2$

Follow-up question: why is octal considered a "shorthand" notation for binary numbers?
解析：There are many references from which students may learn to perform these conversions.  You assistance should be minimal, as these procedures are simple to comprehend and easy to find.
知识点：数字电路, 二进制与数制, Conversion, numeration base

## kup-01297（布尔代数）

*Boolean algebra* is a strange sort of math.  For example, the complete set of rules for Boolean addition is as follows:

$$0 + 0 = 00 + 1 = 11 + 0 = 11 + 1 = 1$$

Suppose a student saw this for the very first time, and was quite puzzled by it.  What would you say to him or her as an explanation for this?  How in the world can $1 + 1 = 1$ and not 2?  And why are there no more rules for Boolean addition?  Where is the rule for $1 + 2$ or $2 + 2$?

答案：Boolean quantities can only have one out of two possible values: either 0 or 1.  There is no such thing as "2" in the set of Boolean numbers.
解析：Boolean algebra is a strange math, indeed.  However, once students understand the limited scope of Boolean quantities, the rationale for Boolean rules of arithmetic make sense.  1 + 1 *must* equal 1, because there is no such thing as "2" in the Boolean world, and the answer certainly can't be 0.
知识点：数字电路, 布尔代数, Boolean algebra, rules of addition

## kup-01298（布尔代数）

Surveying the rules for Boolean addition, the 0 and 1 values seem to resemble the truth table of a very common logic gate.  Which type of gate is this, and what does this suggest about the relationship between Boolean addition and logic circuits?

$$\hbox{\bf{Rules for Boolean addition:}}0 + 0 = 00 + 1 = 11 + 0 = 11 + 1 = 1$$

答案：This set of Boolean expressions resembles the truth table for an OR logic gate circuit, suggesting that Boolean addition may symbolize the logical OR function.
解析：Students need to be able to readily associate fundamental Boolean operations with logic circuits.  If they can see the relationship between the "strange" rules of Boolean arithmetic and something they are already familiar with (i.e. truth tables), the association is made much easier.
知识点：数字电路, 布尔代数, Boolean addition, equivalence to the OR logic function

## kup-01299（布尔代数）

Surveying the rules for Boolean multiplication, the 0 and 1 values seem to resemble the truth table of a very common logic gate.  Which type of gate is this, and what does this suggest about the relationship between Boolean multiplication and logic circuits?

$$\hbox{\bf{Rules for Boolean multiplication:}}0 \times 0 = 00 \times 1 = 01 \times 0 = 01 \times 1 = 1$$

答案：This set of Boolean expressions resembles the truth table for an AND logic gate circuit, suggesting that Boolean multiplication may symbolize the logical AND function.
解析：Students need to be able to readily associate fundamental Boolean operations with logic circuits.  If they can see the relationship between the "strange" rules of Boolean arithmetic and something they are already familiar with (i.e. truth tables), the association is made much easier.
知识点：数字电路, 布尔代数, Boolean multiplication, equivalence to the AND logic function

## kup-01300（布尔代数）

What is the *complement* of a Boolean number?  How do we represent the complement of a Boolean variable, and what logic circuit function performs the complementation function?

答案：A Boolean "complement" is the *opposite* value of a given number.  This is represented either by overbars or prime marks next to the variable (i.e. the complement of $A$ may be written as either $\overline{A}$ or $A'$):

![figure](figures/01300x01.png)
解析：Students need to be able to readily associate fundamental Boolean operations with logic circuits.  If they can see the relationship between the "strange" rules of Boolean arithmetic and something they are already familiar with (i.e. truth tables), the association is made much easier.
知识点：数字电路, 布尔代数, Boolean algebra, definition of a complement

## kup-01301（布尔代数）

Convert the following logic gate circuit into a Boolean expression, writing Boolean sub-expressions next to each gate output in the diagram:

![figure](figures/01301x01.png)

答案：![figure](figures/01301x02.png)
解析：The process of converting gate circuits into Boolean expressions is really quite simple, if you proceed gate by gate.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Logic gate schematic, conversion of gate outputs to Boolean expressions

## kup-01302（布尔代数）

Convert the following relay logic circuit into a Boolean expression, writing Boolean sub-expressions next to each relay coil and lamp in the diagram:

![figure](figures/01302x01.png)

答案：![figure](figures/01302x02.png)
解析：The process of converting relay logic circuits into Boolean expressions is not quite as simple as it is converting gate circuits into Boolean expressions, but it is manageable.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Ladder logic diagram, conversion of rung functions to Boolean expressions

## kup-01303（布尔代数）

Like real-number algebra, Boolean algebra is subject to the laws of *commutation*, *association*, and *distribution*.  These laws allow us to build different logic circuits that perform the same logic function.

For each of the equivalent circuit pairs shown, write the corresponding Boolean law next to it:

$$

![figure](figures/01303x01.png)

![figure](figures/01303x02.png)

$$

Note: the three short, parallel lines represent "equivalent to" in mathematics.

答案：In order, from top to bottom:

$$AB = BA(AB)C = A(BC)(A+B)C = AC + BCA+B = B+A(A+C)B = AB + CB(A+B)+C = A+(B+C)$$
解析：The commutative, associative, and distributive laws of Boolean algebra are identical to the respective laws in real number algebra.  These should not be difficult concepts for your students to understand.  The real benefit of working through these examples is to associate gate and relay logic circuits with Boolean expressions, and to see that Boolean algebra is nothing more than a symbolic means of representing electrical discrete-state (on/off) circuits.  In relating otherwise abstract mathematical concepts to something tangible, students build a much better comprehension of the concepts.
知识点：数字电路, 布尔代数, Boolean algebra; commutative, associative, and distributive laws

## kup-01305（布尔代数）

Shown here are six rules of Boolean algebra (these are not the only rules, of course).

- $A + \overline{A} = 1$

- $A + A = A$

- $A + 1 = 1$

- $AA = A$

- $A + AB = A$

- $A + \overline{A}B = A + B$

Determine which rule (or rules) are being used in the following Boolean reductions:

$$\overline{DF} + \overline{DF} C = \overline{DF}1 + G = 1B + AB = B\overline{FE} + \overline{FE} = \overline{FE}XYZ + \overline{XYZ} = 1GQ + Q = Q\overline{H} \> \overline{H} = \overline{H}\overline{CD} + \overline{CD} = \overline{CD}EF(EF) = EFCD + \overline{C} = \overline{C} + DLNM + ML = LMA \overline{G} F \overline{C} + F \overline{C} \> \overline{G} = F \overline{C} \> \overline{G}\overline{M} + 1 = 1\overline{BC} + BC = 1ABC + CAB = BCAS + STV \overline{Q} = S\overline{DE}(R + 1) = \overline{DE}\overline{RS} \> \overline{SR} = \overline{RS}ABC\overline{D} + D = D + ABCAC\overline{B} + CAD \overline{B} = A \overline{B} CA + T + \overline{W} + \overline{A} + X = 1X \overline{YZ} + \overline{X} = \overline{X} + \overline{YZ}\overline{GFH} \> \overline{HGF} = \overline{FHG}C\overline{AB} + AB = AB + C$$

答案：$$\overline{DF} + \overline{DF} C = \overline{DF}
 \hbox{ \bf Rule: } A + AB = A1 + G = 1
 \hbox{ \bf Rule: } A + 1 = 1B + AB = B
 \hbox{ \bf Rule: } A + AB = A\overline{FE} + \overline{FE} = \overline{FE}
 \hbox{ \bf Rule: } A + A = AXYZ + \overline{XYZ} = 1
 \hbox{ \bf Rule: } A + \overline{A} = 1GQ + Q = Q
 \hbox{ \bf Rule: } A + AB = A\overline{H} \> \overline{H} = \overline{H}
 \hbox{ \bf Rule: } AA = A\overline{CD} + \overline{CD} = \overline{CD}
 \hbox{ \bf Rule: } A + A = AEF(EF) = EF
 \hbox{ \bf Rule: } AA = ACD + \overline{C} = \overline{C} + D
 \hbox{ \bf Rule: } A + \overline{A}B = A + BLNM + ML = LM
 \hbox{ \bf Rule: } A + AB = AA \overline{G} F \overline{C} + F \overline{C} \> \overline{G} = F \overline{C} \> \overline{G}
 \hbox{ \bf Rule: } A + AB = A\overline{M} + 1 = 1
 \hbox{ \bf Rule: } A + 1 = 1\overline{BC} + BC = 1
 \hbox{ \bf Rule: } A + \overline{A} = 1ABC + CAB = BCA
 \hbox{ \bf Rule: } A + A = AS + STV \overline{Q} = S
 \hbox{ \bf Rule: } A + AB = A\overline{DE}(R + 1) = \overline{DE}
 \hbox{ \bf Rule: } A + 1 = 1\overline{RS} \> \overline{SR} = \overline{RS}
 \hbox{ \bf Rule: } AA = AABC \overline{D} + D = D + ABC
 \hbox{ \bf Rule: } A + \overline{A}B = A + BAC \overline{B} + CAD \overline{B} = A \overline{B} C
 \hbox{ \bf Rule: } A + AB = AA + T + \overline{W} + \overline{A} + X = 1
 \hbox{ \bf Rule: } A + \overline{A} = 1
 \hbox{ \bf Rule: } A + 1 = 1X\overline{YZ} + \overline{X} = \overline{X} + \overline{YZ}
 \hbox{ \bf Rule: } A + \overline{A}B = A + B\overline{GFH} \> \overline{HGF} = \overline{FHG}
 \hbox{ \bf Rule: } AA = AC\overline{AB} + AB = AB + C
 \hbox{ \bf Rule: } A + \overline{A}B = A + B$$
解析：Quite frequently (and quite distressingly), I meet students who seem to have the most difficult time relating algebraic rules in their general form to specific instances of reduction.  For example, a student who cannot tell that the rule $A + AB = A$ applies to the expression $QR + R$, or worse yet $B + AB$.  This skill requires time and hard work to master, because it is fundamentally a matter of abstraction: leaping from literal expressions to *similar* expressions, applying patterns from general rules to specific instances.

Questions such as this help students develop this abstraction ability.  Let students explain how they "made the connection" between Boolean rules and the given reductions.  Often, it helps to have a student explain the process to another student, because they are better able than you to put it into terms the struggling students can understand.
知识点：数字电路, 布尔代数, Boolean algebra, practice matching reductions to rules

## kup-01306（布尔代数）

Like real-number algebra, Boolean algebra is subject to certain rules which may be applied in the task of simplifying (reducing) expressions.  By being able to algebraically reduce Boolean expressions, it allows us to build equivalent logic circuits using fewer components.

For each of the equivalent circuit pairs shown, write the corresponding Boolean rule next to it:

$$

![figure](figures/01306x01.png)

![figure](figures/01306x02.png)

![figure](figures/01306x03.png)

$$

Note: the three short, parallel lines represent "equivalent to" in mathematics.

答案：In order, from top to bottom, left to right:

$$A + A = AAA = AA + 0 = AA + 1 = 1\overline{\overline{A}} = AA \times 0 = 0A \times 1 = AA \overline{A} = 0A + \overline{A} = 1A + AB = AA + \overline{A}B = A + B$$
解析：Most of these Boolean rules are identical to their respective laws in real number algebra.  These should not be difficult concepts for your students to understand.  Some of them, however, are unique to Boolean algebra, having no analogue in real-number algebra.  These unique rules cause students the most trouble!

An important benefit of working through these examples is to associate gate and relay logic circuits with Boolean expressions, and to see that Boolean algebra is nothing more than a symbolic means of representing electrical discrete-state (on/off) circuits.  In relating otherwise abstract mathematical concepts to something tangible, students build a much better comprehension of the concepts.
知识点：数字电路, 布尔代数, Boolean algebra; miscellaneous identities and laws

## kup-01307（布尔代数）

A critical electronic system receives DC power from three power supplies, each one feeding through a diode, so that if one power supply develops an internal short-circuit, it will not cause the others to overload:

![figure](figures/01307x01.png)

The only problem with this system is that we have no indication of trouble if just one or two power supplies do fail.  Since the diode system routes power from any available supply(ies) to the critical system, the system sees no interruption in power if one or even two of the power supplies stop outputting voltage.  It would be nice if we had some sort of alarm system installed to alert the technicians of a problem with any of the power supplies, long before the critical system was in jeopardy of losing power completely.

An engineer decides that a relay could be installed at the output of each power supply, prior to the diodes.  Contacts from these relays could then be connected to some sort of alarm device (flashing light, bell, etc.) to alert maintenance personnel of any problem:

![figure](figures/01307x02.png)

**Part 1:** Draw a ladder diagram of the relay contacts powering a warning lamp, in such a way that the lamp energizes if *any one* or more of the power supplies loses output voltage.  Write the corresponding Boolean expression for this circuit, using the letters $A$, $B$, and $C$ to represent the status of relay coils CR1, CR2, and CR3, respectively.

**Part 2:** The solution to Part 1 worked, but unfortunately it generated "nuisance alarms" whenever a technician powered any one of the supplies down for routine maintenance.  The engineer decides that a two-out-of-three-failed alarm system will be sufficient to warn of trouble, while allowing for routine maintenance without creating unnecessary alarms.  Draw a ladder diagram of the relay contacts powering a warning lamp, such that the lamp energizes if *any two* or more power supplies lose output voltage.  The Boolean expression for this is $\overline{A} \> \overline{B} + \overline{B} \> \overline{C} + \overline{A} \> \overline{C}$.

**Part 3:** Management at this facility changed their minds regarding the safety of a two-out-of-three-failed alarm system.  They want the alarm to energize if *any one* of the power supplies fails.  However, they also realize that nuisance alarms generated during routine maintenance are unacceptable as well.  Asking the maintenance crew to come up with a solution, one of the technicians suggests inserting a "maintenance" switch that will disable the alarm during periods of maintenance, allowing for any of the power supplies to be powered down without creating a nuisance alarm.  Modify the alarm circuit of part 1's solution to include such a switch, and correspondingly modify the Boolean expression for the new circuit (call the maintenance switch $M$).

**Part 4:** During one maintenance cycle, a technician accidently left the alarm bypass switch ($M$) actuated after he was done.  The system operated with the power failure alarm disabled for weeks.  When management discovered this, they were furious.  Their next suggestion was to have the bypass switch change the conditions for alarm, such that actuating this "$M$" switch would turn the system from a one-out-of-three-failed alarm into a two-out-of-three-failed alarm.  This way, any one power supply may be taken out of service for routine maintenance, yet the alarm will not be completely de-activated.  The system will still alarm if two power supplies were to fail.  The simplified Boolean expression for this rather complex function is $\overline{A} \> \overline{B} + \overline{C} \> \overline{M} + (\overline{A} + \overline{B})(\overline{C} + \overline{M})$.  Draw a ladder diagram for the alarm circuit based on this expression.

答案：**Part 1 solution:**

![figure](figures/01307x03.png)

**Part 2 solution:**

![figure](figures/01307x04.png)

**Part 3 solution:**

![figure](figures/01307x06.png)

**Part 4 solution:**

![figure](figures/01307x05.png)

Follow-up question: how many contacts on each relay (and on the maintenance switch "$M$") are necessary to implement any of these alarm functions?

Challenge question: can you see any way we could reduce the number of relay contacts necessary in the circuit of solutions 2, yet still achieve the same logic functionality (albeit with a different Boolean expression)?
解析：To be honest, I had fun writing the scenarios for different parts of this problem.  The evolution of this alarm system is typical for an organization.  Someone comes up with an idea, but it doesn't meet all the needs of someone else, so they input their own suggestions, and so on, and so on.  Presenting scenarios such as this not only prepare students for the politics of real work, but also underscore the need to "what if?" thinking: to test the proposed solution before implementing it, so that unnecessary problems are avoided.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into relay logic

## kup-01308（布尔代数）

An engineer hands you a piece of paper with the following Boolean expression on it, and tells you to build a gate circuit to perform that function:

$$A\overline{B} + \overline{C}(A + B)$$

Draw a logic gate circuit for this function.

答案：![figure](figures/01308x01.png)
解析：The process of converting Boolean expressions into logic gate circuits is not quite as simple as converting gate circuits into Boolean expressions, but it is manageable.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic

## kup-01309（布尔代数）

Implement the following Boolean expression in the form of a digital logic circuit:

$$\overline{(\overline{AB} + C)B}$$

Form the circuit by making the necessary connections between pins of these integrated circuits on a solderless breadboard:

![figure](figures/01309x01.png)

答案：The circuit shown is not the only possible solution to this problem:

![figure](figures/01309x02.png)
解析：First things first: did students remember to include the power supply connections to each IC?  This is a very common mistake!

In order to successfully develop a solution to this problem, of course, students must research the "pinouts" of each integrated circuit.  If most students simply present the answer shown to them in the worksheet, challenge them during discussion to present alternative solutions.

Also, ask them this question: "should we connect the unused inputs to either ground or $V_{CC}$, or is it permissible to leave the inputs floating?"  Students should not just give an answer to this question, but be able to support their answer(s) with reasoning based on the construction of this type of logic circuit.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic

## kup-01313（布尔代数）

*Factoring* is a powerful simplification technique in Boolean algebra, just as it is in real-number algebra.  Show how you can use factoring to help simplify the following Boolean expressions:

$$C + CDA\overline{B}C +  A\overline{B} \> \overline{C}XY\overline{Z} + XYZ + XYW\overline{D}EF + AB + \overline{D}E + 0 + ABC$$

答案：You will be expected to show your work (including all factoring) in your answers!

$$C + CD = CA\overline{B}C +  A\overline{B} \> \overline{C} = A\overline{B}XY\overline{Z} + XYZ + XYW = XY\overline{D}EF + AB + \overline{D}E + 0 + ABC = AB + \overline{D}E$$
解析：For some reason, many of my students (who enter my course weak in algebra skills) generally seem to have a lot of trouble with factoring, be it Boolean algebra or regular algebra.  This is unfortunate, as factoring is a powerful analytical tool.  The "trick," if there is any such thing, is recognizing common variables in different product terms, and identifying which of them should be factored out to reduce the expression most efficiently.

Like all challenging things, factoring takes time and practice to learn.  There are no shortcuts, really.
知识点：数字电路, 布尔代数, Boolean algebra, factoring

## kup-01314（布尔代数）

Complete truth tables for the following gates, and also write the Boolean expression for each gate:

![figure](figures/01314x01.png)

The results should be obvious once the truth tables are both complete.  Is there a general principle at work here?  Do you think we would obtain similar results with Negative-OR and NAND gates?  Explain.

答案：![figure](figures/01314x02.png)

Negative-AND gate: $\overline{A} \> \overline{B}$

NOR gate: $\overline{A + B}$
解析：Just a preview of DeMorgan's Theorem here!
知识点：数字电路, 布尔代数

## kup-01315（布尔代数）

Often, we find extended complementation "bars" in Boolean expressions.  A simple example is shown here, where a long bar extends over the Boolean expression $A + B$:

$$\overline{A + B}$$

In this particular case, the expression represents the functionality of a NOR gate.  Many times in the manipulation of Boolean expressions, it is good to be able to know how to eliminate such long bars.  We can't just get rid of the bar, though.  There are specific rules to follow for "breaking" long bars into smaller bars in Boolean expressions.

What other type of logic gate has the same functionality (the same truth table) as a NOR gate, and what is its equivalent Boolean expression?  The answer to this question will demonstrate what rule(s) we need to follow when we "break" a long complementation bar in a Boolean expression.

Another example we could use for learning how to "break bars" in Boolean algebra is that of the NAND gate:

$$\overline{AB}$$

What other type of logic gate has the same functionality (the same truth table) as a NAND gate, and what is its equivalent Boolean expression?  The answer to this question will likewise demonstrate what rule(s) we need to follow when we "break" a long complementation bar in a Boolean expression.

答案：Negative-AND gates have the same functionality as NOR gates, and their equivalent Boolean expression is as such:

$$\overline{A} \> \overline{B}$$

Negative-OR gates have the same functionality as NAND gates, and their equivalent Boolean expression is as such:

$$\overline{A} + \overline{B}$$
解析：This question introduces DeMorgan's Theorem via a process of discovery.  Students, seeing that these equivalent gates pairs have the same functionality, should be able to discern a general pattern (i.e. a rule) for breaking long bars in Boolean expressions.
知识点：数字电路, 布尔代数, Boolean algebra, DeMorgan's Theorem, DeMorgan's Theorem, Boolean algebra

## kup-01316（布尔代数）

Write the Boolean expression for this relay logic circuit, then reduce that expression to its simplest form using any applicable Boolean laws and theorems.  Finally, draw a new relay circuit based on the simplified Boolean expression that performs the exact same logic function.

![figure](figures/01316x01.png)

答案：Original Boolean expression: $\overline{\overline{AB} + C}$

Reduced circuit (no relays needed!):

![figure](figures/01316x02.png)
解析：Ask your students to explain what advantages there may be to using the simplified relay circuit rather than the original (more complex) relay circuit shown in the question.  What significance does this lend to learning Boolean algebra?

This is what Boolean algebra is really for: reducing the complexity of logic circuits.  It is far too easy for students to lose sight of this fact, learning all the abstract rules and laws of Boolean algebra.  Remember, in teaching Boolean algebra, you are supposed to be preparing students to perform manipulations of *electronic circuits*, not just equations.
知识点：数字电路, 布尔代数, Boolean algebra, relay circuit simplification, Boolean algebra, conversion of expression into relay logic

## kup-01317（布尔代数）

Write the Boolean expression for this TTL logic gate circuit, then reduce that expression to its simplest form using any applicable Boolean laws and theorems.  Finally, draw a new gate circuit diagram based on the simplified Boolean expression, that performs the exact same logic function.

![figure](figures/01317x01.png)

答案：Original Boolean expression: $A + \overline{\overline{AB}C}$

Reduced gate circuit:

![figure](figures/01317x02.png)

Challenge question: implement this reduced circuit, using the only remaining gates between the two integrated circuits shown on the original breadboard.
解析：Ask your students to explain what advantages there may be to using the simplified gate circuit rather than the original (more complex) gate circuit shown in the question.  What significance does this lend to learning Boolean algebra?

This is what Boolean algebra is really for: reducing the complexity of logic circuits.  It is far too easy for students to lose sight of this fact, learning all the abstract rules and laws of Boolean algebra.  Remember, in teaching Boolean algebra, you are supposed to be preparing students to perform manipulations of *electronic circuits*, not just equations.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-01318（布尔代数）

Write the Boolean expression for this TTL logic gate circuit, then reduce that expression to its simplest form using any applicable Boolean laws and theorems.  Finally, draw a new gate circuit diagram based on the simplified Boolean expression that performs the exact same logic function.

![figure](figures/01318x01.png)

答案：Original Boolean expression: $\overline{AB + AC}$

Reduced gate circuit:

![figure](figures/01318x02.png)
解析：The Boolean simplification for this particular problem is tricky.  Remind students that complementation bars act as *grouping symbols*, and that parentheses should be used when in doubt to maintain grouping after "breaking bars" with DeMorgan's Theorem.

Ask your students to compare the "simplified" circuit with the original circuit.  Are any advantages apparent to the version given in the answer?  Certainly, the Boolean expression for that version of the circuit is simpler compared to that of the original circuit, but is the circuit itself significantly improved?

This question underscores an important lesson about Boolean algebra and logic simplification in general: just because a mathematical expression is simpler does not necessarily mean that the expression's physical realization will be any simpler than the original!
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-01319（布尔代数）

A student makes a mistake somewhere in the process of simplifying the Boolean expression $\overline{\overline{X}Y + Z}$.  Determine what the mistake is:

$$\overline{\overline{X}Y + Z}\overline{\overline{X}Y} \> \overline{Z}\overline{\overline{X}} + \overline{Y} \> \overline{Z}X + \overline{Y} \> \overline{Z}$$

答案：The correct answer is:

$$(X + \overline{Y})\overline{Z}\hbox*or*X\overline{Z} + \overline{Y} \> \overline{Z}$$

If it is not apparent to you why the student's steps are in error, try this exercise: draw the equivalent gate circuit for each of the expressions written in the student's work.  At the mistaken step, a dramatic change in the circuit configuration will be evident -- a change that clearly cannot be correct.  If all steps are proper, though, changes exhibited in the equivalent gate circuits should all make sense, culminating in a final (simplified) circuit.
解析：An important aspect of long "bars" for students to recognize is that they function as *grouping symbols*.  When applying DeMorgan's Theorem to breaking these bars, students often make the mistake of ignoring the grouping implicit in the original bars.

I highly recommend you take your class through the exercise suggested in the answer, for those who do not understand the nature of the mistake.  Let students draw each expression's equivalent circuit on the board in front of the class so everyone can see, and then let them observe the dramatic change spoken of at the place where the mistake is made.  If students understand what DeMorgan's Theorem means for an individual gate (Neg-AND to NOR, Neg-OR to NAND, etc.), the gate diagrams will clearly reveal to them that something has gone wrong at that step.

For comparison, perform the same step-by-step translation of the *proper* Boolean simplification into gate diagrams.  The transitions between diagrams will make far more sense, and students should be able to get a "circuit's view" of why complementation bars function as grouping symbols.
知识点：数字电路, 布尔代数, Boolean algebra, DeMorgan's Theorem, Boolean algebra, simplification of expression, DeMorgan's Theorem, Boolean algebra

## kup-01320（布尔代数）

Suppose you needed an inverter gate in a logic circuit, but none were available.  You do, however, have a spare (unused) NAND gate in one of the integrated circuits.  Show how you would connect a NAND gate to function as an inverter.

Use Boolean algebra to show that your solution is valid.

答案：![figure](figures/01320x01.png)

For the above solution: $\overline{AA} = \overline{A}$

Follow-up question: are there any other ways to use a NAND gate as an inverter?  The method shown above is not the only valid solution!
解析：Not only is the method shown in the answer not the only valid solution, but it may even be the worst one!  Your students should be able to research or invent alternative inverter connections, so after asking them to present their alternatives, ask the class as a whole to decide which solution is better.  Ask them to consider electrical parameters, such as propagation delay time and fan-out.
知识点：数字电路, 布尔代数, NAND gate, used as an inverter

## kup-01321（布尔代数）

Suppose you needed an inverter gate in a logic circuit, but none were available.  You do, however, have a spare (unused) NOR gate in one of the integrated circuits.  Show how you would connect a NOR gate to function as an inverter.

Use Boolean algebra to show that your solution is valid.

答案：![figure](figures/01321x01.png)

For the above solution: $\overline{A + A} = \overline{A}$

Follow-up question: are there any other ways to use a NOR gate as an inverter?  The method shown above is not the only valid solution!
解析：Not only is the method shown in the answer not the only valid solution, but it may even be the worst one!  Your students should be able to research or invent alternative inverter connections, so after asking them to present their alternatives, ask the class as a whole to decide which solution is better.  Ask them to consider electrical parameters, such as propagation delay time and fan-out.
知识点：数字电路, 布尔代数, NOR gate, used as an inverter

## kup-01322（布尔代数）

NAND and NOR gates both have the interesting property of *universality*.  That is, it is possible to create any logic function at all, using nothing but multiple gates of either type.  The key to doing this is DeMorgan's Theorem, because it shows us how properly applied inversion is able to convert between the two fundamental logic gate types (from AND to OR, and visa-versa).

Using this principle, convert the following gate circuit diagram into one built exclusively of NAND gates (no Boolean simplification, please).  Then, do the same using nothing but NOR gates:

![figure](figures/01322x01.png)

答案：Using nothing but NAND gates:

![figure](figures/01322x02.png)

Using nothing but NOR gates:

![figure](figures/01322x03.png)
解析：Gate universality is not just an esoteric property of logic gates.  There are (or at least were) entire logic systems made up of nothing but one of these gate types!  I once worked with a fellow who maintained gas turbine control systems for crude oil pumping stations.  He told me that he has seen one manufacturer's turbine control system where the discrete logic was nothing but NAND gates, and another manufacturer's system where the logic was nothing but NOR gates.  Needless to say, it was a bit of a challenge for him to transition between the two manufacturers' systems, since it was natural for him to "get used to" one of the gate types after doing troubleshooting work on either type of system.
知识点：数字电路, 布尔代数, NAND gate universality, NOR gate universality

## kup-01323（布尔代数）

What is *DeMorgan's Theorem*?

答案：DeMorgan's Theorem is a rule for Boolean expressions, declaring how long complementation "bars" are to be broken into shorter bars.  I'll let you research the terms of this rule, and explain how to apply it to Boolean expressions.
解析：There are many suitable references for students to be able to learn DeMorgan's Theorem from.  Let them do the research on their own!  Your task is to clarify any misunderstandings after they've done their jobs.
知识点：数字电路, 布尔代数, Boolean algebra, DeMorgan's Theorem (defined), DeMorgan's Theorem, Boolean algebra (defined)

## kup-01362（触发器与锁存器）

Usually, propagation delay is considered an undesirable characteristic of logic gates, which we simply have to live with.  Other times, it is a useful, even necessary, trait.  Take for example this circuit:

![figure](figures/01362x01.png)

If the gates constituting this circuit had zero propagation delay, it would perform no useful function at all.  To verify this sad fact, analyze its steady-state response to a "low" input signal, then to a "high" input signal.  What state is the AND gate's output always in?

Now, consider propagation delay in your analysis by completing a timing diagram for each gate's output, as the input signal transitions from low to high, then from high to low:

![figure](figures/01362x02.png)

What do you notice about the state of the AND gate's output now?

答案：![figure](figures/01362x03.png)

Follow-up question: describe exactly what conditions are necessary to obtain a "high" signal from the output of this circuit, and what determines the duration of this "high" pulse.
解析：Tell your students that this circuit is a special type of *one-shot*, outputting a single pulse of limited duration for each leading-edge transition of the input signal.

Ask your students what we might do if we wanted to make the output pulse of this one-shot circuit longer (or shorter).
知识点：数字电路, 触发器与锁存器, One-shot circuit, exploiting gate propagation delays, Propagation delay, gate circuits, Timing diagram showing propagation delays

## kup-01363（触发器与锁存器）

Determine the final output states over time for the following circuit, built from D-type gated latches:

![figure](figures/01363x01.png)

At what specific times in the pulse diagram does the final output assume the input's state?  How does this behavior differ from the normal response of a D-type latch?

答案：![figure](figures/01363x02.png)

The final output assumes the same logic state as the input only when the enable input signal (B) *transitions* from "high" to "low".
解析：Note that by adding another latch, the overall behavior only slightly resembles the behavior of a D-type latch.  With the addition of the second latch, we've changed this circuit into a *flip-flop*, specifically of the *master-slave* variety.
知识点：数字电路, 触发器与锁存器, D-type flip-flop, master-slave

## kup-01364（触发器与锁存器）

Determine the $Q$ and $\overline{Q}$ output states of this D-type gated latch, given the following input conditions:

![figure](figures/01364x01.png)

Now, suppose we add a propagation-delay-based one-shot circuit to the Enable line of this D-type gated latch.  Re-analyze the output of the circuit, given the same input conditions:

![figure](figures/01364x02.png)

Comment on the differences between these two circuits' responses, especially with reference to the enabling input signal (B).

答案：$$

![figure](figures/01364x03.png)

![figure](figures/01364x04.png)

$$

Follow-up question: one of these circuits is referred to as *edge-triggered*.  Which one is it?

Challenge question: in reality, the output waveforms for both these scenarios will be shifted slightly due to propagation delays within the constituent gates.  Re-draw the true outputs, accounting for these delays.
解析：Discuss with your students the concept of edge-triggering, and how it is implemented in (one of) the circuits in this question.  Ask them to describe any tips they may have discovered for analyzing pulse waveforms.  Specifically, are there any particular times where we need to pay close attention to the D input signal to determine what the outputs do, and any times where we can ignore the D input status?

The challenge question regarding propagation delays is meant to remind students that the perfectly synchronized timing diagrams seen in textbooks are not exactly what happens in real life.  Ask your students to elaborate on what real-life conditions would make such propagation delays relevant.  Are there applications of digital circuits where we can all but ignore such delays?
知识点：数字电路, 触发器与锁存器, D-type flip-flop, edge triggered, One-shot circuit, exploiting gate propagation delays, Propagation delay, gate circuits

## kup-01365（触发器与锁存器）

Shown here are two digital components: a D-type *latch* and a D-type *flip-flop*:

![figure](figures/01365x01.png)

Other than the silly name, what distinguishes a "flip-flop" from a latch?  How do the two circuits differ in function?

答案：A "flip-flop" is a latch that changes output only at the rising or falling *edge* of the clock pulse.
解析：Note to your students that the timing input of a flip-flop is called a *clock* rather than an *enable*.  Ask them to identify what differences in symbolism show this distinction between the two devices.
知识点：数字电路, 触发器与锁存器, Flip-flop, defined, Latch versus flip-flop, Flip-flop versus latch

## kup-01366（触发器与锁存器）

Explain how the addition of a propagation-delay-based one-shot circuit to the enable input of an S-R latch changes its behavior:

![figure](figures/01366x01.png)

Specifically, reference your answer to a truth table for this circuit.

答案：The outputs of this device are allowed to change state only when the "clock" signal (C) is transitioning from low to high:

![figure](figures/01366x02.png)

Challenge question: what exactly happens in the "invalid" state for this S-R flip-flop?
解析：Discuss with your students what happens in this circuit when the clock signal is doing anything other than transitioning from low to high.  What condition(s) are equivalent in a regular S-R gated latch circuit?

The challenge question is especially tricky to answer.  "Invalid" states are easy to determine in regular S-R latch circuits, gated or ungated.  However, because an S-R *flip-flop* is only momentarily "gated" by the edge of the clock signal, the states its outputs fall to after that edge event has passed is much more difficult to determine.
知识点：数字电路, 触发器与锁存器, S-R flip-flop, edge triggered, One-shot circuit, exploiting gate propagation delays, Propagation delay, gate circuits

## kup-01367（触发器与锁存器）

Determine the output states for this S-R flip-flop, given the pulse inputs shown:

![figure](figures/01367x01.png)

答案：![figure](figures/01367x02.png)
解析：In order to successfully answer this question, students will have to identify what the "bubble" means on the clock input, and relate that to the timing diagram.  Ask your students to share any tips they may have regarding the analysis of timing diagrams, specifically what points in the diagram are critical (i.e. what points in time are the only points where the outputs may actually change states).
知识点：数字电路, 触发器与锁存器, Timing diagram, S-R flip-flop

## kup-01368（触发器与锁存器）

An extremely popular variation on the theme of an S-R flip-flop is the so-called *J-K flip-flop* circuit shown here:

![figure](figures/01368x01.png)

Note that an S-R flip-flop becomes a J-K flip-flop by adding another layer of feedback from the outputs back to the enabling NAND gates (which are now three-input, instead of two-input).  What does this added feedback accomplish?  Express your answer in the form of a truth table.

One way to consider the feedback lines going back to the first NAND gates is to regard them as extra *enable* lines, with the $Q$ and $\overline{Q}$ outputs selectively enabling just one of those NAND gates at a time.

答案：![figure](figures/01368x02.png)

Follow-up question: comment on the difference between this truth table, and the truth table for an S-R flip-flop.  Are there any operational advantages you see to J-K flip-flops over S-R flip-flops that makes them so much more popular?
解析：I have found that J-K flip-flop circuits are best analyzed by setting up input conditions (1's and 0's) on a schematic diagram, and then following all the gate output changes at the next clock pulse transition.  A technique that really works well in the classroom for doing this is to project a schematic diagram on a clean whiteboard using an overhead projector or computer projector, then writing the 1 and 0 states with pen on the board.  This allows you to quickly erase the 1's and 0's after each analysis without having to re-draw the schematic diagram.  As always, I recommend you have students actually do the writing, with you taking the role of a coach, helping them rather than simply doing the thinking for them.
知识点：数字电路, 触发器与锁存器, J-K flip-flop circuit, defined

## kup-01369（触发器与锁存器）

Suppose a student wants to build a sound-controlled lamp control circuit, whereby a single clap or other loud burst of noise turns the lamp on, and another single clap turns it off.  The sound-detection and lamp-drive circuitry is shown here:

![figure](figures/01369x01.png)

Add a J-K flip-flop to this schematic diagram to implement the toggling function.

答案：![figure](figures/01369x02.png)
解析：Some students may ask whether there is any significance to using the $\overline{Q}$ output rather than the $Q$.  Discuss this with your students: whether they think it will make any difference, or if it was just an arbitrary choice made by the circuit's designer.  Then, ask them how they would go about *proving* their judgment.

There are plenty of "what if" failure scenarios you could ask your students about here, challenging them to analyze this circuit with a troubleshooting perspective.  If time permits, have some fun with this.
知识点：数字电路, 触发器与锁存器, J-K flip-flop, used as toggle for sound-activated control, J-K flip-flop, toggle mode, Toggle mode, J-K flip-flop

## kup-01370（触发器与锁存器）

Flip-flops often come equipped with *asynchronous input lines* as well as synchronous input lines.  This J-K flip-flop, for example, has both "preset" and "clear" asynchronous inputs:

![figure](figures/01370x01.png)

Describe the functions of these inputs.  Why would we ever want to use them in a circuit?  Explain what the "synchronous" inputs are, and why they are designated by that term.

Also, note that both of the asynchronous inputs are *active-low*.  As a rule, asynchronous inputs are almost always active-low rather than active-high, even if all the other inputs on the flip-flop are active-high.  Why do you suppose this is?

答案："Asynchronous" inputs force the outputs to either the "set" or "reset" state independent of the clock.  "Synchronous" inputs have control over the flip-flop's outputs only when the clock pulse allows.

As for why the asynchronous inputs are active-low, I won't directly give you the answer.  But I will give you a hint: consider a *TTL* implementation of this flip-flop.
解析：Note to your students that sometimes the Preset and Clear inputs are called *direct set* and *direct reset*, respectively.  Review with your students what it means for an input to be "active-low" versus "active-high."  Ask them what consequences might arise if a circuit designer misunderstood the input states and failed to provide the right type of signal to the circuit.
知识点：数字电路, 触发器与锁存器, Asynchronous inputs, flip-flop

## kup-01371（触发器与锁存器）

Explain how you would use an oscilloscope to measure the propagation delay of a semiconductor logic gate.  Draw a schematic diagram, if necessary.  Are the propagation delay times typically equal for a digital gate transitioning from "low" to "high", versus from "high" to "low"?  Consult datasheets to substantiate your answer.

Also, comment on whether or not electromechanical relays have an equivalent parameter to propagation delay.  If so, how do you suppose the magnitude of a relay's delay compares to that of a semiconductor gate, and why?

答案：I'll leave the experimental design details up to you.  However, I will tell you that you do not necessarily have to use a digital storage oscilloscope to "capture" a transient waveform to measure propagation delay, if you apply a little creativity.  Hint: use a signal generator to send a high-frequency square wave to the gate of your choice, and use a non-storage oscilloscope to monitor the results.

And yes, electromechanical relays also have intrinsic delay times, which tend to be *far* greater than those encountered with semiconductor logic gates.
解析：This question makes an excellent in-class demonstration.  It shows this practical parameter in terms the students should be able to kinesthetically relate to.

Hold your students accountable for researching datasheets, rather than just looking up the information in a textbook.  Ultimately, reading datasheets and applications notes written by the manufacturers will keep them abreast of the latest technology much more effectively than textbooks, since most textbooks I've seen tend to lag behind state-of-the-art by a few years at the least.  There is wealth of information to be gained from manufacturers' literature, so prepare your students to use it!

Explain to your students that relays not only have actuation delay, but most of them also exhibit significant contact *bounce* as well.  Contact bounce is a problem especially where relays send signals to solid-state logic circuitry, to a much greater extent than where relays send signals to other relays.  Special-purpose relays can be obtained whose designs minimize actuation time and bounce, but both characteristics are far worse than any equivalent effects in semiconductor logic gates.
知识点：数字电路, 触发器与锁存器, Propagation delay, gate circuits, Propagation delay, relay circuits

## kup-01372（触发器与锁存器）

If the clock frequency driving this flip-flop is 240 Hz, what is the frequency of the flip-flop's output signals (either $Q$ or $\overline{Q}$)?

![figure](figures/01372x01.png)

答案：$f_{out}$ = 120 Hz

Follow-up question: how could you use another flip-flop to obtain a square-wave signal of 60 Hz from this circuit?
解析：Ask your students to think of some practical applications for this type of circuit.  For those who are musically inclined, ask them what the *musical* relationship is between notes whose frequencies are an exact 2:1 ratio (hint: it's the same interval as *eight* white keys on a piano keyboard).  How could a circuit such as this possibly be used in a musical synthesizer?
知识点：数字电路, 触发器与锁存器, Frequency divider, J-K flip-flop

## kup-01373（计数器）

Count from zero to fifteen, in binary, keeping the bits lined up in vertical columns like this:

`0000`

`0001`

`0010`

 . . .

Now, reading from top to bottom, notice the alternating patterns of 0's and 1's in each place (i.e. one's place, two's place, four's place, eight's place) of the four-bit binary numbers.  Note how the least significant bit alternates more rapidly than the most significant bit.  Draw a timing diagram showing the respective bits as waveforms, alternating between "low" and "high" states, and comment on the *frequency* of each of the bits.

答案：![figure](figures/01373x01.png)
解析：The purpose of this question is to get students to relate the well-known binary counting sequence to electrical events: in this case, square-wave signals of different frequency.
知识点：数字电路, 计数器, Count sequence, binary

## kup-01374（计数器）

Shown here is a simple two-bit binary counter circuit:

![figure](figures/01374x01.png)

The $Q$ output of the first flip-flop constitutes the least significant bit (LSB), while the second flip-flop's $Q$ output constitutes the most significant bit (MSB).

Based on a timing diagram analysis of this circuit, determine whether it counts in an *up* sequence (00, 01, 10, 11) or a *down* sequence (00, 11, 10, 01).  Then, determine what would have to be altered to make it count in the other direction.

答案：This counter circuit counts in the *down* direction.  I'll let you figure out how to alter its direction of count!
解析：Actually, the counting sequence may be determined simply by analyzing the flip-flops' actions after the first clock pulse.  Writing a whole timing diagram for the count sequence may help some students to understand how the circuit works, but the more insightful students will be able to determine its counting direction without having to draw any timing diagram at all.
知识点：数字电路, 计数器, Counter circuit, up versus down sequence

## kup-01375（计数器）

Draw the schematic diagram for a four-bit binary "up" counter circuit, using J-K flip-flops.

答案：The circuit shown here is not the only valid solution!

![figure](figures/01375x01.png)

Follow-up question: what *other* configuration of J-K flip-flops could be used to make a four bit binary "up" counter?
解析：Be sure to discuss the follow-up question with your students.  It is important that they understand how to make both "up" and "down" counters using J-K flip-flops, and that there are two basic methods to make each direction of counter.
知识点：数字电路, 计数器, Counter circuit, 4-bit

## kup-01384（触发器与锁存器）

A common type of rotary encoder is one built to produce a *quadrature* output:

![figure](figures/01384x01.png)

The two LED/phototransistor pairs are arranged in such a way that their pulse outputs are always 90$^{o}$ out of phase with each other.  Quadrature output encoders are useful because they allow us to determine direction of motion as well as incremental position.

Building a quadrature direction detector circuit is easy, if you use a D-type flip-flop:

![figure](figures/01384x02.png)

Analyze this circuit, and explain how it works.

答案：The operation of this circuit is quite easy to understand if you draw a pulse diagram for it and analyze the flip-flop's output over time.  When the encoder disk spins clockwise, the $Q$ output goes high; when counterclockwise, the $Q$ goes low.

Follow-up question: comment on the notation used for this circuit's output.  What does the label "$CW / \overline{CCW}$" tell you, without having to analyze the circuit at all?
解析：Quadrature direction-detection circuits such as this become important when encoders are linked to digital counter circuits.  The complemented notation is also very common in counter circuits.

Students may show a reluctance to draw a timing diagram when they approach this problem, even when they realize the utility of such a diagram.  Instead, many will try to figure the circuit out just by looking at it.  Note the emphasis on the word "try."  This circuit is much more difficult to figure out without a timing diagram!  Withhold your explanation of this circuit until each student shows you a timing diagram for it.  Emphasize the fact that this step, although it consumes a bit of time, is actually a time-saver in the end.
知识点：数字电路, 触发器与锁存器, D-type flip-flop, used to detect direction of quadrature encoder motion, Encoder, rotary, quadrature output, Quadrature encoder (rotary)

## kup-01385（触发器与锁存器）

The flip-flop circuit shown here is classified as *synchronous* because both flip-flops receive clock pulses at the exact same time:

![figure](figures/01385x01.png)

Define the following parameters:

- Set-up time

- Hold time

- Propagation delay time

- Minimum clock pulse duration

Then, explain how each of these parameters is relevant in the circuit shown.

答案：The clock frequency must be slow enough that there is adequate *set-up time* before the next clock pulse.  The *propagation delay time* of FF1 must also be larger than the *hold time* of FF2.  And, of course, the pulse width of the clock signal must be long enough for both flip-flops to reliably "clock."
解析：I could have simply asked students to define the terms, but where's the fun in that?  Seriously, though, these concepts will make far more sense to students when they are viewed in a practical context.  After all, the whole purpose of teaching these concepts is so students will be able to *apply* them, right?
知识点：数字电路, 触发器与锁存器, Hold time, defined for flip-flop circuit, Set-up time, defined for flip-flop circuit

## kup-01388（计数器）

Counter circuits built by cascading the output of one flip-flop to the clock input of the next flip-flop are generally referred to as *ripple* counters.  Explain why this is so.  What happens in such a circuit that earns it the label of "ripple"?  Is this effect potentially troublesome in circuit operation, or is it something of little or no consequence?

答案：When these counters increment or decrement, they do so in such a way that the respective output bits change state in rapid sequence ("rippling") rather than all at the same time.  This creates false count outputs for very brief moments of time.

Whether or not this constitutes a problem in a digital circuit depends on the circuit's tolerance of false counts.  In many circuits, there are ways to avoid this problem without resorting to a re-design of the counter.
解析：If your students have studied binary adder circuits, they should recognize the term "ripple" in a slightly different context.  Different circuit, same problem.
知识点：数字电路, 计数器, Counter circuit, ripple, Ripple counter circuit

## kup-01396（计数器）

A style of counter circuit that completely circumvents the "ripple" effect is called the *synchronous* counter:

![figure](figures/01396x01.png)

Complete a timing diagram for this circuit, and explain why this design of counter does not exhibit "ripple" on its output lines:

![figure](figures/01396x02.png)

Challenge question: to *really* understand this type of counter circuit well, include propagation delays in your timing diagram.

答案：The timing diagram shown here is ideal, with no propagation delays shown:

![figure](figures/01396x03.png)

However, even with propagation delays included (equal delays for each flip-flop), you should find there is still no "ripple" effect in the output count.
解析："Walk" through the timing diagram given in the answer, and have students explain how the logic states correspond to a two-bit binary counting sequence.
知识点：数字电路, 计数器, Counter, synchronous

## kup-01397（计数器）

A student just learned how a two-bit synchronous binary counter works, and he is excited about building his own.  He does so, and the circuit works perfectly.

![figure](figures/01397x01.png)

After that success, student tries to expand on their success by adding more flip-flops, following the same pattern as the two original flip-flops:

![figure](figures/01397x02.png)

Unfortunately, this circuit didn't work.  The sequence it generates is not a binary count.  Determine what the counting sequence of this circuit is, and then try to figure out what modifications would be required to make it count in a proper binary sequence.

答案：The errant count sequence is as such, with only eight unique states (there should be sixteen!): 0000, 0001, 0010, 0111, 1000, 1001, 1010, and 1111.  A corrected up-counter circuit would look like this:

![figure](figures/01397x03.png)
解析：I like to introduce students to synchronous counter circuitry by first having them examine a circuit that doesn't work.  After seeing a two-bit synchronous counter circuit, it makes intuitive sense to most people that the same cascaded flip-flop strategy should work for synchronous counters with more bits, but it doesn't.  When students understand why the simple scheme doesn't work, they are prepared to understand why the correct scheme does.
知识点：数字电路, 计数器, Counter, synchronous

## kup-01398（计数器）

Complete a timing diagram for this synchronous counter circuit, and identify the direction of its binary count:

$$

![figure](figures/01398x01.png)

![figure](figures/01398x02.png)

$$

答案：This circuit counts *down*:

![figure](figures/01398x03.png)
解析：Discuss with your students how to relate timing diagrams to binary counts (as shown in the answer).
知识点：数字电路, 计数器, Counter, synchronous down

## kup-01399（计数器）

The following circuit is a two-bit synchronous binary up/down counter:

![figure](figures/01399x01.png)

Explain what would happen if the upper AND gate's output were to become "stuck" in the high state regardless of its input conditions.  What effect would this kind of failure have on the counter's operation?

答案：The counter would not be able to count in the "up" direction.  When commanded to count that direction, the LSB would toggle between 0 and 1, but the MSB would not change state.
解析：The purpose of this question is to get students to understand how a synchronous up/down counter works, in the context of analyzing the effects of a component failure.
知识点：数字电路, 计数器, Counter, synchronous up/down, Troubleshooting, logic gate circuit

## kup-01400（计数器）

Synchronous counter circuits tend to confuse students.  The circuit shown here is the design that most students think ought to work, but actually doesn't:

![figure](figures/01400x01.png)

Shown here is an up/down synchronous counter design that *does* work:

![figure](figures/01400x02.png)

Explain why this circuit is able to function properly (counting in either direction), while the first circuit is not able to count properly at all.  What do those "extra" gates do to make the counter circuit function as it should.  Hint: to more easily compare the up/down counter to the faulty up counter initially shown, connect the Up/$\overline{\hbox{Down}}$ control line high, and then disregard any lines and gates that become disabled as a result.

答案：The "extra" AND gates allow higher-level bits to toggle if and only if *all* preceding bits are high.
解析：Although the up/down counter circuit may look overwhelmingly complex at first, it is actually quite simple once students recognize the intent of the AND and OR gates: to "select" either the $Q$ or $\overline{Q}$ signal to control subsequent flip-flops.
知识点：数字电路, 计数器, Counter, synchronous

## kup-01401（计数器）

Supposed we used J-K flip-flops with asynchronous inputs (Preset and Clear) to build a counter:

![figure](figures/01401x01.png)

With the asynchronous lines paralleled as such, what are we able to make the counter do now that we weren't before we had asynchronous inputs available to us?

答案：Now, we are able to force the counter to zero (0000) or full count (1111) at will.
解析：Ask your students why this feature might be useful.  Can they think of any applications involving a counter circuit where it would be practical to force its output to either zero or full count regardless of the clock's action?
知识点：数字电路, 计数器, Counter, synchronous, Asynchronous input, flip-flop

## kup-01402（计数器）

Suppose we had two four-bit synchronous up/down counter circuits, which we wished to *cascade* to make one eight-bit counter.  Draw the necessary connecting wires (and any extra gates) between the two four-bit counters to make this possible:

![figure](figures/01402x01.png)

After deciding how to cascade these counters, imagine that you are in charge of building and packaging four-bit counter circuits.  The customers who buy your counters might wish to cascade them as you did here, but they won't have the ability to "go inside" the packaging as you did to connect to any of the lines between the various flip-flops.  This means you will have to provide any necessary cascading lines as inputs and outputs on your pre-packaged counters.  Think carefully about how you would choose to build and package your four-bit "cascadable" counters, and then draw a schematic diagram.

答案：This first solution requires some elimination of wires and one gate from the front end of the second counter . . .

![figure](figures/01402x02.png)

. . . while this solution does only requires different AND gates (3-input instead of 2-input) on the first flip-flop stage of the second counter:

![figure](figures/01402x03.png)

I'll let you decide how you might wish to package your four-bit counter circuits, so as to allow easy cascading.  This will be an excellent topic for classroom discussion!

Follow-up question: why isn't the following circuit an acceptable solution?

![figure](figures/01402x04.png)
解析：Figuring out how to cascade the two four-bit counters is the easy part.  The challenge is to "think ahead" in designing a four-bit counter with all the necessary connections to make cascading easy for the end-user.  Make this the center of discussion on this particular question.
知识点：数字电路, 计数器, Cascading digital counters, Counter cascading

## kup-01403（计数器）

The part number 74HCT163 integrated circuit is a high-speed CMOS, four-bit, synchronous binary counter.  It is a pre-packaged unit, will all the necessary flip-flops and selection logic enclosed to make your design work easier than if you had to build a counter circuit from individual flip-flops.  Its block diagram looks something like this (power supply terminals omitted, for simplicity):

![figure](figures/01403x01.png)

Research the function of this integrated circuit, from manufacturers' datasheets, and explain the function of each input and output terminal.

答案：- $P_0$, $P_1$, $P_2$, and $P_3$ = parallel load data inputs

- $Q_0$, $Q_1$, $Q_2$, and $Q_3$ = count outputs

- $CP$ = Clock pulse input

- $\overline{MR}$ = Master reset input

- $\overline{SPE}$ = Synchronous parallel enable input

- $PE$ = Enable input

- $TE$ = Enable input

- $TC$ = Terminal count output (sometimes called *ripple carry output*, or $RCO$)

Follow-up question: both the reset ($\overline{MR}$) and preset ($\overline{SPE}$) inputs are synchronous for this particular counter circuit.  Explain the significance of this fact in regard to how we use this IC.
解析：Ultimately, your students will most likely be working with pre-packaged counters more often than counters made up of individual flip-flops.  Thus, they need to understand the nomenclature of counters, their common pin functions, etc.  If possible, allow for the group presentation of datasheets by having a computer projector available, so students may show the datasheets they've downloaded from the internet to the rest of the class.

Something your students may notice when researching datasheets is how different manufacturers give the same IC pins different names.  This may make the interpretation of inputs and outputs on the given symbol more difficult, if the particular datasheet researched by the student does not use the same labels as I do!  This is a great illustration of datasheet variability, covered in a way that students are not likely to forget.
知识点：数字电路, 计数器, Counters, prepackaged, Counter cascading

## kup-01404（计数器）

Determine the *modulus* (MOD) of a four-bit binary counter.  Determine the modulus of two four-bit binary counters cascaded to make an eight-bit binary counter.

答案：Four bit counter modulus = 16.

Eight bit counter modulus = 256.

Follow-up question: is it possible for a four-bit counter to have a modulus equal to some value other than 16?  Give an example!
解析：The real purpose of this question is to get students to find out what term "modulus" means, and how it relates to counter bits.
知识点：数字电路, 计数器, Modulus, digital counter

## kup-01405（计数器）

Suppose you had an astable multivibrator circuit that output a very precise 1 Hz square-wave signal, but you had an application which requires a pulse once every *minute* rather than once every second.  Knowing that there are 60 seconds in a minute, can you think of a way to use digital counters to act as a "frequency divider" so that every 60 multivibrator pulses equates to 1 output pulse?

You don't have a divide-by-60 counter available, but you do have several divide-by-10 ("decade") counters at your disposal.  Engineer a solution using these counter units:

![figure](figures/01405x01.png)

Note: assume these counter ICs have *asynchronous* resets.

答案：Cascade two decade counters together, with a NAND gate to decode when the output is equal to 60:

![figure](figures/01405x02.png)

Follow-up question: why can't we take the divide-by-60 pulse from the RCO output of the second counter, as we could with the divide-by-10 pulse from the first counter?

Challenge question: re-design this circuit so that the output is a square wave with a duty cycle of 50\% ("high" for 30 seconds, then "low" for 30 seconds), rather than a narrow pulse every 60 seconds.
解析：Tell your students that counter circuits are quite often used as frequency dividers.  Discuss the challenge question with them, letting them propose and discuss multiple solutions to the problem.

The "note" in the question about the asynchronous nature of the counter reset inputs is very important, as synchronous-reset counter ICs would not behave the same.  Discuss this with your students, showing them how counters with synchronous reset inputs would yield a divide-by-61 ratio.

Incidentally, a divide-by-60 counter circuit is precisely what we would need to arrive at a 1 Hz pulse waveform from a 60 Hz powerline frequency signal, which is a neat "trick" for obtaining a low-speed clock of relatively good accuracy without requiring a crystal-controlled local oscillator.  (Where the "mains" power is 50 Hz instead of 60 Hz, you would need a divide-by-50 counter -- I know, I know . . .)  If time permits, ask your students to think of how they could condition the 60Hz sine-wave (120 volt!) standard powerline voltage into a 60 Hz square-wave pulse suitable for input into such a frequency divider/counter circuit.
知识点：数字电路, 计数器, Frequency division, digital, Modulus, digital counter

## kup-01406（计数器）

A student builds a four-bit asynchronous counter circuit using CMOS J-K flip-flops.  It seems to work . . . most of the time.  Every once in a while, the count suddenly and mysteriously "jumps" out of sequence, to a value that is completely wrong.  Even stranger than this is the fact that it seems to happen every time the student waves their hand next to the circuit.

What do you suspect the problem to be?

答案：This is a mistake I see students making all the time.  The fact that the circuit is built with CMOS components, and fails whenever an object comes near it, is a strong hint that the problem is related to stray static electric charges.  It is an easily corrected problem, caused by the student not taking time to connect *all* the pins of their flip-flops properly.
解析：I didn't exactly reveal the source of trouble in the answer, but I gave enough hints that anyone familiar with CMOS should be able to tell what it is!  This truly is a problem I've seen many times with my students!
知识点：数字电路, 计数器, Troubleshooting, logic gate circuit (CMOS)

## kup-01427（计数器）

Determine the output pulses for this counter circuit, known as a *Johnson counter*, assuming that all $Q$ outputs begin in the low state:

$$

![figure](figures/01427x01.png)

![figure](figures/01427x02.png)

$$

答案：![figure](figures/01427x03.png)

Follow-up question: if used as a frequency divider, what is the input:output ratio of this circuit?  How difficult would it be to design a Johnson counter with a different division ratio?
解析：Discuss with your students how Johnson counters are quite different from binary-sequence counters, and how this uniqueness allows certain counting functions to be implemented much easier (using fewer gates) than other types of counter circuits.
知识点：数字电路, 计数器, Johnson counter circuit, Counter circuit, Johnson

## kup-01464（触发器与锁存器）

A scientist is using a microprocessor system to monitor the boolean ("high" or "low") status of a particle sensor in her high-speed nuclear experiment.  The problem is, the nuclear events detected by the sensor come and go much faster than the microprocessor is able to sample them.  Simply put, the pulses output by the sensor are too brief to be "caught" by the microprocessor every time:

![figure](figures/01464x01.png)

She asks several technicians to try and fix the problem.  One tries altering the microprocessor's program to achieve a faster sampling rater, to no avail.  Another recalibrates the particle sensor to react slower, but this only results in missed data (because the real world data does not slow down accordingly!).  No solution tried so far works, because the fundamental problem is that the microprocessor is just too slow to "catch" the extremely short pulse events coming from the particle sensor.  What is required is some kind of external circuit to "read" the sensor's state at the leading edge of a sample pulse, and then hold that digital state long enough for the microprocessor to reliably register it.

Finally, another electronics technician comes along and proposes this solution, but then goes on vacation, leaving you to implement it:

![figure](figures/01464x02.png)

Explain how this D-type flip-flop works to solve the problem, and what action the microprocessor has to take on the output pin to make the flip-flop function as a detector for multiple pulses.

答案：The flip-flop becomes "set" every time a pulse comes from the sensor.  The microprocessor must clear the flip-flop after reading the captured pulse, so the flip-flop will be ready to capture and hold a new pulse.

Challenge question: what logic family of flip-flop would you recommend be used for this application, given the need for extremely fast response?  Don't just say "TTL," either.  Research the fastest modern logic family in current manufacture!
解析：This is a very practical application for a D-type flip-flop, and also an introduction to one of the pitfalls of microprocessor-based data acquisition systems.  Explain to your students that the finite time required for a microprocessor to cycle through its program may lead to conditions such as this where real-time events are missed because the microprocessor was "busy" doing other things at the time.
知识点：数字电路, 触发器与锁存器, D-type flip-flop, used as a pulse detector (sample-and-hold) circuit, Sample-and-hold circuit, digital

## kup-01475（计数器）

The following circuit is known as a *Johnson counter*:

![figure](figures/01475x01.png)

Describe the output of this circuit, as measured from the $Q$ output of the far right flip-flop, assuming that all flip-flops power up in the reset condition.

Also, explain what this modified version of the above Johnson counter circuit will do, in each of the five selector switch positions:

![figure](figures/01475x02.png)

答案：Johnson counters provide a divide-by-$n$ frequency reduction.  The second counter circuit shown has the ability to select different values for $n$.
解析：Strictly speaking, this circuit is a *divide-by-*$2n$ counter, because the frequency division ratio is equal to twice the number of flip-flops.

The final (\#5) switch position is interesting, and should be discussed among you and your students.
知识点：数字电路, 计数器, Counter circuit, Johnson, Johnson counter circuit

## kup-02759（逻辑门与真值表）

Identify the type of logic gate shown in this schematic diagram, and explain why it has the name it does:

![figure](figures/02759x01.png)

答案：This is an **OR** gate, so named because its output goes high if either input A is high *or* input B is high.

Follow-up question: replace the two SPDT switches with SPST switches, complete with pullup or pulldown resistors as necessary.
解析：Your students should have no great difficulty identifying this particular logic gate if they have a good digital electronics reference book at their disposal.
知识点：数字电路, 逻辑门与真值表, OR logic gate, defined

## kup-02760（逻辑门与真值表）

Identify the type of logic gate shown in this schematic diagram, and explain why it has the name it does:

![figure](figures/02760x01.png)

答案：This is an **AND** gate, so named because its output goes high only if input A is high *and* input B is high.

Follow-up question: show how a light-emitting diode could be connected to the output of this logic gate to provide visual indication of its output state.

Challenge question: show how this logic gate could drive a high-current load such as a solenoid or an electric motor.
解析：Your students should have no great difficulty identifying this particular logic gate if they have a good digital electronics reference book at their disposal.
知识点：数字电路, 逻辑门与真值表, AND logic gate, defined

## kup-02761（逻辑门与真值表）

Identify the type of logic gate shown in this schematic diagram, and explain why it has the name it does:

![figure](figures/02761x01.png)

答案：This is an **inverter** gate, so named because its output is always the opposite (inverted) state as the input.

Note: inverter gates are often shown like this instead:

![figure](figures/02761x02.png)

Note: inverter gates are sometimes referred to as **NOT** gates, because when the input is high, the output will *not* be high.
解析：Your students should have no great difficulty identifying this particular logic gate if they have a good digital electronics reference book at their disposal.
知识点：数字电路, 逻辑门与真值表, Inverter logic gate, defined, NOT logic gate, defined

## kup-02762（逻辑门与真值表）

Crude logic gates circuits may be constructed out of nothing but diodes and resistors.  Take for example this logic gate circuit:

![figure](figures/02762x01.png)

Identify what type of logic function is represented by this gate circuit (AND, OR, inverter, etc.).  Also, trace the directions of all currents in this circuit.

答案：This is an AND gate circuit.

![figure](figures/02762x02.png)

Follow-up question: show how the two SPDT switches could be replaced by SPST switches (without the need for pullup or pulldown resistors).

Challenge question: explain why it may be impractical to design this diode-resistor gate circuit to directly drive an LED so that it lights up when the output state is "high."
解析：Diode-resistor gate circuits such as this are rarely used in real digital circuitry because they have no capacity to *amplify* weak input signals.  They also have no capacity for signal inversion, rendering them incapable of representing a great many logic function types.  Gates made from transistors are much preferred over diode-resistor technology.
知识点：数字电路, 逻辑门与真值表, Logic gate (AND), made from diodes and resistors

## kup-02763（逻辑门与真值表）

Crude logic gates circuits may be constructed out of nothing but diodes and resistors.  Take for example this logic gate circuit:

![figure](figures/02763x01.png)

Identify what type of logic function is represented by this gate circuit (AND, OR, inverter, etc.).

答案：This is an OR gate circuit.
解析：Diode-resistor gate circuits such as this are rarely used in real digital circuitry because they have no capacity to *amplify* weak input signals.  They also have no capacity for signal inversion, rendering them incapable of representing a great many logic function types.  Gates made from transistors are much preferred over diode-resistor technology.
知识点：数字电路, 逻辑门与真值表, Logic gate (OR), made from diodes and resistors

## kup-02776（布尔代数）

Identify each of these logic gates by name, and complete their respective truth tables:

![figure](figures/02776x01.png)

答案：![figure](figures/02776x02.png)
解析：In order to familiarize students with the standard logic gate types, I like to given them practice with identification and truth tables each day.  Students need to be able to recognize these logic gate types at a glance, or else they will have difficulty analyzing circuits that use them.
知识点：数字电路, 布尔代数, Logic gate symbol identification, Truth tables for different gate types

## kup-02777（布尔代数）

The following set of mathematical expressions is the *complete* set of "times tables" for the Boolean number system:

$$0 \times 0 = 00 \times 1 = 01 \times 0 = 01 \times 1 = 1$$

Now, nothing seems unusual at first about this table of expressions, since they appear to be the same as multiplication understood in our normal, everyday system of numbers.  However, what is unusual is that these four statements comprise the entire set of rules for Boolean multiplication!

Explain how this can be so, being that there is no statement saying $1 \times 2 = 2$ or $2 \times 3 = 6$.  Where are all the other numbers besides 0 and 1?

答案：Boolean quantities can only have one out of two possible values: either 0 or 1.  There is no such thing as "2" -- or any other digit besides 0 or 1 for that matter -- in the set of Boolean numbers!
解析：Some students with background in computers may ask if Boolean is the same as binary.  The answer to this very good question is "no."  Binary is simply a *numeration system* for expressing real numbers, while Boolean is a completely different number system (like integer numbers are to irrational numbers, for example).  It is possible to count arbitrarily high in binary, but you can only count as high as "1" in Boolean.
知识点：数字电路, 布尔代数, Boolean algebra, 0 and 1 as the only possible numbers, Boolean algebra, rules of multiplication

## kup-02778（布尔代数）

Write the Boolean expression for each of these logic gates, showing how the output ($Q$) algebraically relates to the inputs ($A$ and $B$):

![figure](figures/02778x01.png)

答案：![figure](figures/02778x02.png)
解析：In order to familiarize students with Boolean algebra and how it relates to logic gate circuitry, I like to give them daily practice with questions such as this.  Students need to be able to recognize these logic gate types at a glance, and also be able to associate the proper Boolean expression with each one, or else they will have difficulty analyzing logic circuits later on.
知识点：数字电路, 布尔代数, Boolean expressions for different gate types

## kup-02779（布尔代数）

There are three fundamental operations in Boolean algebra: addition, multiplication, and inversion.  Each of these operations has an equivalent logic gate function and an equivalent relay circuit configuration.  Draw the corresponding gate and ladder logic diagrams for each:

$$

![figure](figures/02779x01.png)

![figure](figures/02779x03.png)

![figure](figures/02779x05.png)

$$

答案：$$

![figure](figures/02779x02.png)

![figure](figures/02779x04.png)

![figure](figures/02779x06.png)

$$
解析：These three equivalencies will be vital for students to master as they study combinational logic circuits and complex relay logic circuits!
知识点：数字电路, 布尔代数, Boolean algebra: addition, multiplication, and inversion equated to gate and switch circuits

## kup-02780（布尔代数）

Identify each of these relay logic functions by name (AND, OR, NOR, etc.) and complete their respective truth tables:

![figure](figures/02780x01.png)

答案：![figure](figures/02780x02.png)
解析：In order to familiarize students with standard switch contact configurations, I like to given them practice with identification and truth tables each day.  Students need to be able to recognize these ladder logic sub-circuits at a glance, or else they will have difficulty analyzing more complex relay circuits that use them.
知识点：数字电路, 布尔代数, Ladder logic diagram, Logic functions, implemented with electromechanical relays

## kup-02781（布尔代数）

Write the Boolean expression for each of these relay logic circuits, showing how the output ($Q$) algebraically relates to the inputs ($A$ and $B$):

![figure](figures/02781x01.png)

答案：![figure](figures/02781x02.png)
解析：In order to familiarize students with Boolean algebra and how it relates to relay logic circuitry, I like to give them daily practice with questions such as this.  Students need to be able to figure out how each one of these ladder logic circuits works, and also be able to associate the proper Boolean expression with each one, or else they will have difficulty analyzing more complex relay circuits later on.
知识点：数字电路, 布尔代数, Boolean expressions for different relay logic circuit configurations

## kup-02782（布尔代数）

Convert the following logic gate circuit into a Boolean expression, writing Boolean sub-expressions next to each gate output in the diagram:

![figure](figures/02782x01.png)

答案：![figure](figures/02782x02.png)
解析：The process of converting gate circuits into Boolean expressions is really quite simple, if you proceed gate by gate.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Logic gate schematic, conversion of gate outputs to Boolean expressions

## kup-02783（布尔代数）

Convert the following logic gate circuit into a Boolean expression, writing Boolean sub-expressions next to each gate output in the diagram:

![figure](figures/02783x01.png)

答案：![figure](figures/02783x02.png)
解析：The process of converting gate circuits into Boolean expressions is really quite simple, if you proceed gate by gate.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Logic gate schematic, conversion of gate outputs to Boolean expressions

## kup-02785（布尔代数）

Convert the following relay logic circuit into a Boolean expression, writing Boolean sub-expressions next to each relay coil and lamp in the diagram:

![figure](figures/02785x01.png)

答案：![figure](figures/02785x02.png)
解析：The process of converting relay logic circuits into Boolean expressions is not quite as simple as it is converting gate circuits into Boolean expressions, but it is manageable.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Ladder logic diagram, conversion of rung functions to Boolean expressions

## kup-02786（布尔代数）

Convert the following relay logic circuit into a Boolean expression, writing Boolean sub-expressions next to each relay coil and lamp in the diagram:

![figure](figures/02786x01.png)

答案：![figure](figures/02786x02.png)
解析：The process of converting relay logic circuits into Boolean expressions is not quite as simple as it is converting gate circuits into Boolean expressions, but it is manageable.  Have your students share whatever methods or "tricks" they use to write the expressions with the rest of the class.
知识点：数字电路, 布尔代数, Ladder logic diagram, conversion of rung functions to Boolean expressions

## kup-02796（布尔代数）

An automotive engineer wants to design a logic circuit that prohibits the engine in a car from being started unless the driver is pressing the clutch pedal while turning the ignition switch to the "start" position.  The purpose of this feature will be to prevent the car from moving forward while being started if ever the transmission is accidently left in gear.

Suppose we designate the status of the ignition switch "start" position with the Boolean variable $S$ (1 = start; 0 = run or off), and the clutch pedal position with the Boolean variable $C$ (1 = clutch pedal depressed; 0 = clutch pedal in normal, unpressed position).  Write a Boolean expression for the starter solenoid status, given the start switch ($S$) and clutch ($C$) statuses.  Then, draw a logic gate circuit to implement this Boolean function.

答案：Boolean expression:

$$SC$$

Logic gate circuit:

![figure](figures/02796x01.png)
解析：This is not a very complicated function to express or implement, the point of this question being mostly to introduce students to a practical use of logic gates and Boolean algebra.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic, Boolean algebra, conversion of written function into expression

## kup-02797（布尔代数）

Use Boolean algebra to simplify the following logic gate circuit:

![figure](figures/02797x01.png)

答案：![figure](figures/02797x02.png)
解析：Have your students explain the entire process they used in simplifying the gate circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02798（布尔代数）

Use Boolean algebra to simplify the following logic gate circuit:

![figure](figures/02798x01.png)

答案：![figure](figures/02798x02.png)
解析：Have your students explain the entire process they used in simplifying the gate circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02799（布尔代数）

Use Boolean algebra to simplify the following logic gate circuit:

![figure](figures/02799x01.png)

答案：![figure](figures/02799x02.png)
解析：Have your students explain the entire process they used in simplifying the gate circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02800（布尔代数）

Use Boolean algebra to simplify the following logic gate circuit:

![figure](figures/02800x01.png)

答案：![figure](figures/02800x02.png)
解析：Have your students explain the entire process they used in simplifying the gate circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02801（布尔代数）

Use Boolean algebra to simplify the following expression, then draw a logic gate circuit for the simplified expression:

$$\overline{A} \> \overline{B} \> \overline{C} + \overline{A} \> \overline{B} \> C + A \> \overline{B} \> \overline{C} + A \> \overline{B} \> C$$

答案：![figure](figures/02801x01.png)
解析：Have your students explain the entire process they used in answering this question: simplifying the expression using Boolean algebra techniques, and developing a gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic, Boolean algebra, simplification of expression

## kup-02802（布尔代数）

Simplify this logic gate circuit, which uses nothing but NAND gates to accomplish a certain logic function:

![figure](figures/02802x01.png)

答案：![figure](figures/02802x02.png)
解析：This question stands as an example of how NAND gates may be used to construct different types of logic functions.  In fact, with a sufficient quantity of NAND gates, *any* logic function may be built.  This is why NAND gates are said to be "universal."
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification, NAND gate universality

## kup-02803（布尔代数）

Simplify this logic gate circuit, which uses nothing but NOR gates to accomplish a certain logic function:

![figure](figures/02803x01.png)

答案：![figure](figures/02803x02.png)
解析：This question stands as an example of how NOR gates may be used to construct different types of logic functions.  In fact, with a sufficient quantity of NOR gates, *any* logic function may be built.  This is why NOR gates are said to be "universal."
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification, NOR gate universality

## kup-02804（布尔代数）

A student makes a mistake somewhere in the process of simplifying the following Boolean expression:

$$AB + A(B+C)AB + AB + CAB + C$$

Determine where the mistake was made, and what the proper sequence of steps should be to simplify the original expression.

答案：An error was made in the second step (distribution).  The correct sequence of steps is as follows:

$$AB + A(B+C)AB + AB + ACAB + ACA(B + C)$$
解析：An interesting way to sharpen students' understanding of algebraic techniques is to have them view someone else's incorrect work and find the error(s).  Ultimately, algebraic reduction is really just an exercise in pattern recognition.  Anything you can do to help your students recognize the correct patterns will help them become better at using algebra.
知识点：数字电路, 布尔代数, Boolean algebra, simplification of expression

## kup-02805（布尔代数）

Shown here are eight rules of Boolean algebra (these are not the only rules, of course).

- $A + \overline{A} = 1$

- $A + A = A$

- $A + 1 = 1$

- $AA = A$

- $A \> \overline{A} = 0$

- $A(B + C) = AB + AC$

- $A + AB = A$

- $A + \overline{A}B = A + B$

Determine which rule is being used in each step of the following Boolean simplification:

$$AB + B(B + \overline{C}) + \overline{B}CAB + BB + B\overline{C} + \overline{B}CAB + B + B\overline{C} + \overline{B}CAB + B + \overline{B}CAB + B + CB + C$$

答案：$$AB + B(B + \overline{C}) + \overline{B}C\hbox{**Rule: **} A(B + C) = AB + ACAB + BB + B\overline{C} + \overline{B}C\hbox{**Rule: **} AA = AAB + B + B\overline{C} + \overline{B}C\hbox{**Rule: **} A + AB = AAB + B + \overline{B}C\hbox{**Rule: **} A + \overline{A}B = A + BAB + B + C\hbox{**Rule: **} A + AB = AB + C$$
解析：Quite frequently (and quite distressingly), I meet students who seem to have the most difficult time relating algebraic rules in their general form to specific instances of reduction.  For example, a student who cannot tell that the rule $A + AB = A$ applies to the expression $QR + R$, or worse yet $B + AB$.  This skill requires time and hard work to master, because it is fundamentally a matter of abstraction: leaping from literal expressions to *similar* expressions, applying patterns from general rules to specific instances.

Questions such as this help students develop this abstraction ability.  Let students explain how they "made the connection" between Boolean rules and the given reductions.  Often, it helps to have a student explain the process to another student, because they are better able than you to put it into terms the struggling students can understand.
知识点：数字电路, 布尔代数, Boolean algebra, practice matching reductions to rules

## kup-02806（布尔代数）

Shown here are nine rules of Boolean algebra (these are not the only rules, of course).

- $A + \overline{A} = 1$

- $A + A = A$

- $A + 1 = 1$

- $AA = A$

- $A(1) = A$

- $A \> \overline{A} = 0$

- $A(B + C) = AB + AC$

- $A + AB = A$

- $A + \overline{A}B = A + B$

Determine which rule is being used in each step of the following Boolean simplification:

$$\overline{C}F + F(A + \overline{B}) + C\overline{C}F + AF + \overline{B}F + CC + F + AF + \overline{B}FC + F(1 + A + \overline{B})C + F(1)C + F$$

答案：$$\overline{C}F + F(A + \overline{B}) + C\hbox**Rule: ** A(B + C) = AB + AC\overline{C}F + AF + \overline{B}F + C\hbox**Rule: ** A + \overline{A}B = A + BC + F + AF + \overline{B}F\hbox{(Factoring)}C + F(1 + A + \overline{B})\hbox**Rule: ** A + 1 = 1C + F(1)\hbox**Rule: ** A(1) = AC + F$$
解析：Quite frequently (and quite distressingly), I meet students who seem to have the most difficult time relating algebraic rules in their general form to specific instances of reduction.  For example, a student who cannot tell that the rule $A + AB = A$ applies to the expression $QR + R$, or worse yet $B + AB$.  This skill requires time and hard work to master, because it is fundamentally a matter of abstraction: leaping from literal expressions to *similar* expressions, applying patterns from general rules to specific instances.

Questions such as this help students develop this abstraction ability.  Let students explain how they "made the connection" between Boolean rules and the given reductions.  Often, it helps to have a student explain the process to another student, because they are better able than you to put it into terms the struggling students can understand.
知识点：数字电路, 布尔代数, Boolean algebra, practice matching reductions to rules

## kup-02811（布尔代数）

The *Law of Distribution* in boolean algebra is identical to the law of distribution in "normal" algebra:

$$A(B + C) = AB + AC \hbox{
 *Applying the Law of Distribution*}$$

While the process of distribution is not difficult to understand, the reverse of distribution (called *factoring*) seems to be a more difficult process for many students to master:

$$AB + AC = A(B + C) \hbox{
 *Factoring A out of each term*}$$

Survey the following examples of factoring, and then describe what this process entails.  What pattern(s) are you looking for when trying to factor a Boolean expression?

$$CD + AD + BD = D(C + A + B)X \overline{Y} \> \overline{Z} + \overline{X} \> \overline{Y} \> Z = \overline{Y}(X \overline{Z} + \overline{X} \> Z)J + JK = J(1 + K)AB + ABCD + BCD + B = B(A + ACD + CD + 1)$$

答案：When factoring, you must look for variables *common* to each product term.

Follow-up question: if implemented with digital logic gates, which of these two expressions would require the fewest components?

$$A(B + C)AB + AC$$
解析：Factoring really does seem to be a more difficult pattern-recognition skill to master than distribution, the latter being self-explanatory to many students.  The purpose of this question is to get students to recognize and articulate the pattern-matching process involved with factoring.  Once students have a working explanation of how to factor (especially if phrased in their own words), they will be better equipped to do so when needed.
知识点：数字电路, 布尔代数, Boolean algebra, factoring

## kup-02812（布尔代数）

Use Boolean algebra to simplify the following relay (ladder logic) circuit:

![figure](figures/02812x01.png)

答案：![figure](figures/02812x02.png)
解析：Have your students explain the entire process they used in simplifying the relay circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new relay circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, relay circuit simplification

## kup-02813（布尔代数）

Use Boolean algebra to simplify the following relay (ladder logic) circuit:

![figure](figures/02813x01.png)

答案：![figure](figures/02813x02.png)
解析：Have your students explain the entire process they used in simplifying the relay circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new relay circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, relay circuit simplification

## kup-02814（布尔代数）

Use Boolean algebra to simplify the following relay (ladder logic) circuit:

![figure](figures/02814x01.png)

答案：![figure](figures/02814x02.png)
解析：Have your students explain the entire process they used in simplifying the relay circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new relay circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, relay circuit simplification

## kup-02815（布尔代数）

Use Boolean algebra to simplify the following relay (ladder logic) circuit:

![figure](figures/02815x01.png)

答案：![figure](figures/02815x02.png)
解析：Have your students explain the entire process they used in simplifying the relay circuit: developing the Boolean expression, simplifying that expression using Boolean algebra techniques, and then developing a new relay circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, relay circuit simplification

## kup-02816（布尔代数）

An Exclusive-OR gate has the following Boolean expression:

$$A\overline{B} + \overline{A}B$$

Draw the schematic diagram for a gate circuit exhibiting this Boolean function, constructed entirely from NAND gates.

答案：![figure](figures/02816x01.png)
解析：An interesting feature of this circuit is the final three NAND gates: two NAND gates feeding into a third NAND gate is equivalent to two AND gates feeding into an OR gate, thanks to DeMorgan's Theorem!
知识点：数字电路, 布尔代数, NAND gate universality

## kup-02818（布尔代数）

Use Boolean algebra to simplify the following expression, then draw a logic gate circuit for the simplified expression:

$$A(B + AB) + AC$$

答案：![figure](figures/02818x01.png)
解析：Have your students explain the entire process they used in answering this question: simplifying the expression using Boolean algebra techniques, and developing a gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic, Boolean algebra, simplification of expression

## kup-02819（布尔代数）

Use Boolean algebra to simplify the following expression, then draw a logic gate circuit for the simplified expression:

$$(A + B)(\overline{A} + \overline{B})$$

答案：![figure](figures/02819x01.png)

Challenge question: identify the specific logic gate type that will perform this Boolean function using just a single gate.
解析：Have your students explain the entire process they used in answering this question: simplifying the expression using Boolean algebra techniques, and developing a gate circuit from the simplified Boolean expression.  By having your students share their thought processes with the whole class, you will increase the level of learning on the parts of presenter and viewer alike.  Students presenting their solutions will gain a better understanding of how it works because the act of presenting helps consolidate what they already know.  Students viewing the presentation will get to see another person's technique (rather than just the instructor's), which will allow them to see examples of how to do these processes cast in slightly different terms.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic, Boolean algebra, simplification of expression

## kup-02820（布尔代数）

Complete the truth tables for these two Boolean expressions:

$$\hbox{Output } = \overline{A} + B$$

| A | B | Output |
| --- | --- | --- |
| 0 | 0 |  |
| 0 | 1 |  |
| 1 | 0 |  |
| 1 | 1 |  |

$$\hbox{Output } = A + \overline{A}B$$

| A | B | Output |
| --- | --- | --- |
| 0 | 0 |  |
| 0 | 1 |  |
| 1 | 0 |  |
| 1 | 1 |  |

答案：$$\hbox{Output } = \overline{A} + B$$

| A | B | Output |
| --- | --- | --- |
| 0 | 0 | 1 |
| 0 | 1 | 1 |
| 1 | 0 | 0 |
| 1 | 1 | 1 |

$$\hbox{Output } = A + \overline{A}B$$

| A | B | Output |
| --- | --- | --- |
| 0 | 0 | 0 |
| 0 | 1 | 1 |
| 1 | 0 | 1 |
| 1 | 1 | 1 |
解析：Ask your students to explain exactly how they figured out the "Output" states to fill in the blanks in the truth tables, for the different input combinations.  Ask them also to compare and contrast this process with that of figuring out the truth table for a given logic gate circuit.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into truth table

## kup-02821（布尔代数）

Complete the truth tables for these two Boolean expressions:

$$\hbox{Output } = \overline{A} + \overline{B} + C$$

| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 |  |
| 0 | 0 | 1 |  |
| 0 | 1 | 0 |  |
| 0 | 1 | 1 |  |
| 1 | 0 | 0 |  |
| 1 | 0 | 1 |  |
| 1 | 1 | 0 |  |
| 1 | 1 | 1 |  |

$$\hbox{Output } = A(B + AC + \overline{A})$$

| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 |  |
| 0 | 0 | 1 |  |
| 0 | 1 | 0 |  |
| 0 | 1 | 1 |  |
| 1 | 0 | 0 |  |
| 1 | 0 | 1 |  |
| 1 | 1 | 0 |  |
| 1 | 1 | 1 |  |

答案：$$\hbox{Output } = \overline{A} + \overline{B} + C$$

| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 | 1 |
| 0 | 0 | 1 | 1 |
| 0 | 1 | 0 | 1 |
| 0 | 1 | 1 | 1 |
| 1 | 0 | 0 | 1 |
| 1 | 0 | 1 | 1 |
| 1 | 1 | 0 | 0 |
| 1 | 1 | 1 | 1 |

$$\hbox{Output } = A(B + AC + \overline{A})$$

| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 | 0 |
| 0 | 0 | 1 | 0 |
| 0 | 1 | 0 | 0 |
| 0 | 1 | 1 | 0 |
| 1 | 0 | 0 | 0 |
| 1 | 0 | 1 | 1 |
| 1 | 1 | 0 | 1 |
| 1 | 1 | 1 | 1 |
解析：Ask your students to explain exactly how they figured out the "Output" states to fill in the blanks in the truth tables, for the different input combinations.  Ask them also to compare and contrast this process with that of figuring out the truth table for a given logic gate circuit.

It is especially educational if you ask your students to suggest techniques for *quickly* determining truth table states, based on certain features of the Boolean expression.  For instance, there is a way we can tell the first four "Output" states in the truth table (reading top to bottom) will be 0 without having to plug values into the expression for B and C.  Discuss with your students how we can look at the expression, seeing A as a multiplier for the sum within the parentheses, and immediately conclude that half of the truth table outputs will be 0.
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into truth table

## kup-02828（布尔代数）

Use DeMorgan's Theorem, as well as any other applicable rules of Boolean algebra, to simplify the following expression so there are no more complementation bars extending over multiple variables:

$$\overline{ \overline{AB} + \overline{AC} }$$

答案：Simplified expression:

$$ABC$$
解析：Have your students demonstrate exactly what they did (step by step) to simplify this expression, sharing their problem-solving strategies with the whole class.
知识点：数字电路, 布尔代数, Boolean algebra, simplification of expression (using DeMorgan's Theorem)

## kup-02829（布尔代数）

Use DeMorgan's Theorem, as well as any other applicable rules of Boolean algebra, to simplify the following expression so there are no more complementation bars extending over multiple variables:

$$\overline{ \overline{XY \overline{Z}} Y }$$

答案：Simplified expression:

$$\overline{Y} + X \overline{Z}$$
解析：Have your students demonstrate exactly what they did (step by step) to simplify this expression, sharing their problem-solving strategies with the whole class.
知识点：数字电路, 布尔代数, Boolean algebra, simplification of expression (using DeMorgan's Theorem)

## kup-02830（布尔代数）

Use DeMorgan's Theorem, as well as any other applicable rules of Boolean algebra, to simplify the following expression so there are no more complementation bars extending over multiple variables:

$$\overline{ \overline{J + K} JL }$$

答案：Simplified expression:

$$\hbox{(Expression is always equal to 1)}$$
解析：Have your students demonstrate exactly what they did (step by step) to simplify this expression, sharing their problem-solving strategies with the whole class.

Ask your students to determine what a non-variable solution means for a circuit such as this in a practical sense.  What would they suspect if they tried to simplify a digital circuit and obtained this kind of result?
知识点：数字电路, 布尔代数, Boolean algebra, simplification of expression (using DeMorgan's Theorem)

## kup-02831（布尔代数）

An automobile manufacturer needs a logic circuit to perform a specific task in its new line of cars.  These cars will be equipped with a "headlight left on" alarm that sounds any time these two conditions are met: headlights on and ignition switch off.  Draw the schematic diagram of a logic gate circuit that will implement this alarm, constructed entirely out of NAND gates.

答案：![figure](figures/02831x01.png)

Follow-up question: suppose the alarm unit required more current than the final NAND gate could source.  Add a transistor "buffer" stage to the logic gate circuit to drive additional current to the alarm.

Challenge question: explain how the following NOR gate circuit performs the exact same logic function with fewer components:

![figure](figures/02831x02.png)
解析：This question is a really good one to ask your students *how* they arrived at a solution.  It is easy enough to simply look at the given answer and repeat it, but of course the intent of this question is to get students to think how they might design such a circuit completely on their own.
知识点：数字电路, 布尔代数, NAND gate universality

## kup-02832（布尔代数）

Shown here is the ladder logic diagram for a fire alarm system, where the activation of any alarm switch opens that (normally-closed) switch contact and sounds the alarm:

![figure](figures/02832x01.png)

Write the Boolean expression for this relay circuit, then simplify that expression using DeMorgan's Theorem and draw a new relay circuit implementing the simplified expression.

答案：Original circuit expression:

$$\overline{ \overline{A} \> \overline{B} \> \overline{C} \> \overline{D} \> \overline{E} }$$

Simplified expression and circuit:

$$A + B + C + D + E

![figure](figures/02832x02.png)

$$

Follow-up question: which circuit (the original or the one show above) is more practical from a fail-safe standpoint?  In other words, which circuit will give the *safest* result in the event of a switch or wiring failure?
解析：Here students see that even though two circuits are functionally identical (at least according to their respective Boolean expressions), they may not behave quite the same under adverse conditions (i.e. faulted switches or wiring).  This is a very important thing for them to see, because it underscores the practical need to look beyond the immediate design criteria (Boolean function) and consider other parameters (failure mode).
知识点：数字电路, 布尔代数, DeMorgan's Theorem, Boolean algebra, Ladder logic diagram, conversion of rung functions to Boolean expressions

## kup-02833（布尔代数）

Draw a schematic for a logic gate circuit using nothing but two-input NOR gates that mimics the operation of this relay circuit:

![figure](figures/02833x01.png)

答案：![figure](figures/02833x02.png)

Follow-up question: note the manner in which NOR gates are used as inverters in this circuit.  Compare this against the following (alternative) method:

![figure](figures/02833x03.png)

Are there any distinct advantages you see to either method?
解析：In my very first technical job, I worked as a CNC maintenance technician in a small machine shop, maintaining computer-controlled machine tools such as mills and lathes.  A really neat project I got to work on at that job was the conversion of a 1970's era American-made machine tool to modern Japanese computer control.  A lot of logic in that old machine tool was implemented using relays, and we replaced the cabinets full of relays with solid-state logic in the Japanese control computer.  Actually, the solid state logic was a *programmable logic controller* or *PLC* function inside the Japanese control computer rather than discrete semiconductor logic gates.  However, we very well could have replaced relays with hard-wired gates.  The purpose of this question, if you haven't guessed by now, is to familiarize students with the concept of replacing electromechanical relays with semiconductor logic gates, especially identical logic gates such as NOR gates which are "universal."
知识点：数字电路, 布尔代数, Boolean algebra, conversion of expression into gate logic, Boolean algebra, DeMorgan's Theorem

## kup-02860（布尔代数）

Sum-of-Products (SOP) expressions may be implemented by a combination of AND and OR gates, as such:

![figure](figures/02860x01.png)

Use DeMorgan's Theorem to prove that this NAND gate circuit performs the exact same function:

![figure](figures/02860x02.png)

答案：I'll leave the proof up to you!
解析：This is a very practical application of DeMorgan's Theorem.  Being able to use all NAND gates to implement an SOP function is a bonus over having to use separate AND and OR integrated circuit packages (one IC instead of two in this particular case).
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification (using DeMorgan's Theorem)

## kup-02891（逻辑门与真值表）

One way to think of the basic logic gate types (all but the XOR and XNOR gates) is to consider what single input state guarantees a certain output state.  For example, we could describe the function of an OR gate as such:

$$\hbox*Any high input guarantees a high output.*$$

Identify what type of gate is represented by each of the following phrases:

- Any high input guarantees a low output.

- Any low input guarantees a high output.

- Any low input guarantees a low output.

答案：- Any high input guarantees a low output: **NOR** gate.

- Any low input guarantees a high output: **NAND** gate.

- Any low input guarantees a low output: **AND** gate.
解析：This is a very useful way to think of the different logic gate types, as often you are faced with a choice of which gate type to use for a specific function in a digital circuit based on a requirement cast in these terms ("Any *blank* input guarantees a *blank* output").

For example, we might need a gate to perform a "disable" function for a digital signal:

![figure](figures/02891x01.png)

Considered in terms of what input state forces a low output, the choice to use an AND gate becomes obvious.
知识点：数字电路, 逻辑门与真值表, Truth tables for different gate types

## kup-02895（二进制与数制）

Digital computers communicate with external devices through *ports*: sets of terminals usually arranged in groups of 4, 8, 16, or more (4 bits = 1 *nybble*, 8 bits = 1 *byte*, 16 bits = 2 bytes).  These terminals may be set to high or low logic states by writing a program for the computer that sends a numerical value to the port.  For example, here is an illustration of a microcontroller being instructed to send the hexadecimal number `F3` to port A and `2C` to port B:

![figure](figures/02895x01.png)

Suppose we wished to use the upper four bits of port A (pins 7, 6, 5, and 4) to drive the coils of a stepper motor in this eight-step sequence:

- {Step $1$:} `0001`

- {Step $2$:} `0011`

- {Step $3$:} `0010`

- {Step $4$:} `0110`

- {Step $5$:} `0100`

- {Step $6$:} `1100`

- {Step $7$:} `1000`

- {Step $8$:} `1001`

As each pin goes high, it drives a power MOSFET on, which sends current through that respective coil of the stepper motor.  By following a "shift" sequence as shown, the motor will rotate a small amount for each cycle.

Write the necessary sequence of numbers to be sent to port A to generate this specific order of bit shifts, in hexadecimal.  Leave the lower four bit of port A all in the low logic state.

答案：- {Step $1$:} $10_{16}$

- {Step $2$:} $30_{16}$

- {Step $3$:} $20_{16}$

- {Step $4$:} $60_{16}$

- {Step $5$:} $40_{16}$

- {Step $6$:} $\hbox{C}0_{16}$

- {Step $7$:} $80_{16}$

- {Step $8$:} $90_{16}$

Follow-up question: write the same sequence in decimal rather than hexadecimal:

- {Step $1$:}

- {Step $2$:}

- {Step $3$:}

- {Step $4$:}

- {Step $5$:}

- {Step $6$:}

- {Step $7$:}

- {Step $8$:}
解析：Although the root of this question is nothing more than binary-to-hexadecimal conversion, it also introduces students to the concept of controlling bit states in microcomputer ports by writing hex values.  As such, this question is *very* practical!

In case students ask, let them know that a dollar sign prefix is sometimes used to denote a hexadecimal number.  Other times, the prefix 0x is used (e.g., \$F3 and 0xF3 mean the same thing).
知识点：数字电路, 二进制与数制, Conversion, numeration base, Microcontroller, used to drive a stepper motor, Port, microcomputer output

## kup-02906（布尔代数）

Two very important rules of simplification in Boolean algebra are as follows:

- Rule 1: $A + AB = A$

- Rule 2: $A + \overline{A}B = A + B$

Not only are these two rules confusingly similar, but many students find them difficult to successfully apply to situations where a Boolean expression uses different variables (letters), such as here:

$$\overline{R}ST + \overline{R}$$

Here, it is the first rule that applies ($A + AB = A$) and not the second rule ($A + \overline{A}B = A + B$), giving a simplification of:

$$\overline{R}$$

Try to apply these two rules to the following Boolean expressions, identifying which rule directly applies, or if neither rule directly applies:

- $FGH + G$

- $\overline{C} + CF$

- $\overline{AB}C + A$

- $RS + \overline{R}$

- $\overline{AB} + ABC$

- $\overline{AB}C + C$

- $\overline{R}V\overline{W} + \overline{R}$

- $\overline{X} \> \overline{Y} Z + \overline{XY}$

- $\overline{J} \> \overline{K} L M + \overline{J}K$

- $\overline{E}HF + F\overline{E}$

答案：- $FGH + G = G$ (Rule 1)

- $\overline{C} + CF = \overline{C} + F$ (Rule 2)

- $\overline{AB}C + A$
 (Neither rule applies)

- $RS + \overline{R} = \overline{R} + S$ (Rule 2)

- $\overline{AB} + ABC = \overline{AB} + C$ (Rule 2)

- $\overline{AB}C + C = C$ (Rule 1)

- $\overline{R}V\overline{W} + \overline{R} = \overline{R}$ (Rule 1)

- $\overline{X} \> \overline{Y} Z + \overline{XY}$
 (Neither rule applies)

- $\overline{J} \> \overline{K} L M + \overline{J}K$
 (Neither rule applies)

- $\overline{E}HF + F\overline{E} = \overline{E}F$ (Rule 1)
解析：Many students find the substitution of Boolean variables (going from the A's and B's of canonical rules to the different variables of real expressions where the rules are to be applied) very mysterious and difficult.  Problems such as this give them practice learning to identify the rules' *patterns* despite similarities or differences in the actual variables (letters) used.
知识点：数字电路, 布尔代数, Boolean algebra, identifying proper forms of rules

## kup-02914（逻辑门与真值表）

Many types of logic gate circuits are built with more than two inputs.  These are useful, even necessary, in some digital circuit applications.  Research the part numbers and datasheets of the following logic gate integrated circuits:

- Triple 3-input NOR gate

- Dual 4-input AND gate

- Single 8-input NAND gate

答案：It would be far too easy for you to look here for the answers!  Research the website of a digital IC manufacturer, or consult a reference book, to find the part numbers and datasheets you're looking for.  Be prepared to show at least one datasheet for class discussion.
解析：If you haven't already, ask your students to provide a sample truth table for any of these gates.
知识点：数字电路, 逻辑门与真值表, Four-input logic gates, Logic gate circuits, with more than two inputs, Three-input logic gates

## kup-02915（逻辑门与真值表）

Complete the truth table for a three-input AND gate:

![figure](figures/02915x01.png)

| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 |  |
| 0 | 0 | 1 |  |
| 0 | 1 | 0 |  |
| 0 | 1 | 1 |  |
| 1 | 0 | 0 |  |
| 1 | 0 | 1 |  |
| 1 | 1 | 0 |  |
| 1 | 1 | 1 |  |

答案：| A | B | C | Output |
| --- | --- | --- | --- |
| 0 | 0 | 0 | 0 |
| 0 | 0 | 1 | 0 |
| 0 | 1 | 0 | 0 |
| 0 | 1 | 1 | 0 |
| 1 | 0 | 0 | 0 |
| 1 | 0 | 1 | 0 |
| 1 | 1 | 0 | 0 |
| 1 | 1 | 1 | 1 |

Follow-up question: how do you suppose the truth tables would look like for three-input OR, NOR, and NAND gates?  Explain how one may transition from the regular two-input gates to gate circuits with more than two inputs.  What remains the same despite additional input lines?
解析：There isn't much to comment on here, but this is a concept some students do not immediately see (how gates work with more than two inputs).
知识点：数字电路, 逻辑门与真值表, Truth table, for 3-input AND gate

## kup-02932（布尔代数）

Write the Boolean expression for this logic gate circuit, then reduce that expression to its simplest form using any applicable Boolean laws and theorems.  Finally, draw a new gate circuit diagram based on the simplified Boolean expression that performs the exact same logic function.

![figure](figures/02932x01.png)

答案：Original Boolean expression: $\overline{AB} \> \overline{BC}$

Reduced gate circuit:

![figure](figures/02932x02.png)
解析：This particular circuit is an example of how a combinational logic function may be implemented using nothing but NAND gates.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02933（布尔代数）

Write the Boolean expression for this logic gate circuit, then reduce that expression to its simplest form using any applicable Boolean laws and theorems.  Finally, draw a new gate circuit diagram based on the simplified Boolean expression that performs the exact same logic function.

![figure](figures/02933x01.png)

答案：Original Boolean expression: $\overline{\overline{\overline{AB} C} A}$

Reduced gate circuit:

![figure](figures/02933x02.png)
解析：This particular circuit is an example of how a combinational logic function may be implemented using nothing but NAND gates.
知识点：数字电路, 布尔代数, Boolean algebra, gate circuit simplification

## kup-02934（触发器与锁存器）

Determine the output states for this J-K flip-flop, given the pulse inputs shown:

![figure](figures/02934x01.png)

答案：![figure](figures/02934x02.png)
解析：Ask students to identify those regions on the timing diagram where the flip-flop is being *set*, *reset*, and *toggled*.
知识点：数字电路, 触发器与锁存器, Timing diagram, J-K flip-flop

## kup-02935（触发器与锁存器）

Plain S-R latch circuits are "set" by activating the $S$ input and de-activating the $R$ input.  Conversely, they are "reset" by activating the $R$ input and de-activating the $S$ input.  Gated latches and flip-flops, however, are a little more complex:

![figure](figures/02935x01.png)

Describe what input conditions have to be present to force each of these multivibrator circuits to *set* and to *reset*.

For the S-R gated latch:

- Set by . . .

- Reset by . . .

For the S-R flip-flop:

- Set by . . .

- Reset by . . .

答案：For the S-R gated latch:

- Set by making $S$ high, $R$ low, and $E$ high.

- Reset by making $R$ high, $S$ low, and $E$ high.

For the S-R flip-flop:

- Set by making $S$ high, $R$ low, and $C$ transition from low to high.

- Reset by making $R$ high, $S$ low, and $C$ transition from low to high.
解析：The purpose of this question is to review the definitions of "set" and "reset," as well as to differentiate latches from flip-flops.
知识点：数字电路, 触发器与锁存器, Latch versus flip-flop, Flip-flop versus latch

## kup-02936（触发器与锁存器）

Determine what input conditions are necessary to set, reset, and toggle these two J-K flip-flops:

![figure](figures/02936x01.png)

For the J-K flip-flop with active-high inputs:

- Set by . . .

- Reset by . . .

- Toggle by . . .

For the J-K flip-flop with active-low inputs:

- Set by . . .

- Reset by . . .

- Toggle by . . .

答案：In *either* case, you cause the flip-flop to go into these three modes by doing the following:

- Set by *activating* $J$, *deactivating* $K$, and *clocking* $C$.

- Reset by *activating* $K$, *deactivating* $J$, and *clocking* $C$.

- Toggle by *activating* $J$ and $K$ simultaneously, and *clocking* $C$.

Specifically, though, here is what you would need to do to each flip-flop, stated in terms of "high" and "low" logic states:

For the J-K flip-flop with active-high inputs:

- Set by making $J$ high, $K$ low, and $C$ transition from low to high.

- Reset by making $K$ high, $J$ low, and $C$ transition from low to high.

- Toggle by making $J$ high, $K$ high, and $C$ transition from low to high.

For the J-K flip-flop with active-low inputs:

- Set by making $K$ high, $J$ low, and $C$ transition from high to low.

- Reset by making $J$ high, $K$ low, and $C$ transition from high to low.

- Toggle by making $J$ low, $K$ low, and $C$ transition from high to low.
解析：This question reviews the basic modes of J-K flip-flops, as well as the significance of active-low inputs.
知识点：数字电路, 触发器与锁存器, Active low versus active high inputs, on J-K flip-flops, J-K flip-flop, modes of

## kup-02937（触发器与锁存器）

Locate a manufacturer's datasheet for a flip-flop IC, and research the following parameters:

- Flip-flop type (S-R, D, J-K)

- Part number

- ANSI/IEEE standard symbol

- How many asynchronous inputs

- Minimum setup and hold times (shown in timing diagrams)

答案：I'll let you do the research on this question!
解析：In case students claim they "could not find any parts to research," suggest the following:

- 74107

- 74109

- 74112

- 40174

- 40175
知识点：数字电路, 触发器与锁存器, Datasheet, flip-flop IC, Hold time, flip-flop, Setup time, flip-flop

## kup-02938（触发器与锁存器）

A student has an idea to make a J-K flip-flop toggle: why not just connect the $J$, $K$, and Clock inputs together and drive them all with the same square-wave pulse?  If the inputs are active-high and the clock is positive edge-triggered, the $J$ and $K$ inputs should both go "high" at the same moment the clock signal transitions from low to high, thus establishing the necessary conditions for a toggle ($J$=1, $K$=1, clock transition):

![figure](figures/02938x01.png)

Unfortunately, the J-K flip-flop refuses to toggle when this circuit is built.  No matter how many clock pulses it receives, the $Q$ and $\overline{Q}$ outputs remain in their original states -- the flip-flop remains "latched."  Explain the practical reason why the student's flip-flop circuit idea will not work.

答案：With all inputs tied together, there is zero setup time on the $J$ and $K$ inputs before the clock pulse rises.
解析：The purpose of this question is to get students to think about setup time, and to see its importance by providing a scenario where the circuit will not work because this parameter has been ignored.
知识点：数字电路, 触发器与锁存器, Hold time, flip-flop, Setup time, flip-flop

## kup-02939（触发器与锁存器）

Determine the output states for this J-K flip-flop, given the pulse inputs shown:

![figure](figures/02939x01.png)

答案：![figure](figures/02939x02.png)
解析：Ask students to identify those regions on the timing diagram where the flip-flop is being *set*, *reset*, and *toggled*.
知识点：数字电路, 触发器与锁存器, Timing diagram, J-K flip-flop

## kup-02940（触发器与锁存器）

Determine the output states for this D flip-flop, given the pulse inputs shown:

![figure](figures/02940x01.png)

答案：![figure](figures/02940x02.png)
解析：Ask students to identify those regions on the timing diagram where the flip-flop is being *set* and *reset*.
知识点：数字电路, 触发器与锁存器, Timing diagram, D-type flip-flop

## kup-02948（逻辑门与真值表）

Suppose you needed a two-input AND gate, but happened to have an unused 3-input AND gate in one of the integrated circuits ("chips") already in the system you were building.  Of course, you could just add another IC containing 2-input AND gates, but it seems a shame to waste the 3-input gate already there.

Explain what you would need to do with the third input terminal on this gate in order to use it as a 2-input AND gate:

![figure](figures/02948x01.png)

Now, explain what to do with each of the following gates' third inputs, in order to use each of them as 2-input gates:

![figure](figures/02948x02.png)

In each case, describe why your solution works.

答案：![figure](figures/02948x03.png)
解析：A helpful way for students to think about this question is to consider gates in terms of what input state *forces* the output to go to a particular state.  For example, AND gate outputs are forced low by any low input, therefore the unused input had better not be tied to ground -- the only remaining option is to tie it high.
知识点：数字电路, 逻辑门与真值表, Unused inputs on multiple-input logic gates

## kup-02952（计数器）

Here is an eight-bit counter comprised of two four-bit 74HCT163 synchronous binary counters cascaded together:

![figure](figures/02952x01.png)

Explain how this counter circuit works, and also determine which output bit is the LSB and which is the MSB.

Now, examine this eight-bit counter comprised of the same two ICs:

![figure](figures/02952x02.png)

Explain how this counter circuit works, and how its operation differs from the previous eight-bit counter circuit.

答案：The first circuit shows two four-bit counters cascaded together in a *ripple* fashion.  The second circuit shows the same two four-bit counters cascaded in a *synchronous* fashion.  In both cases, $Q_0$ of the left counter is the LSB and $Q_3$ of the right counter is the MSB.

Follow-up question: comment on which method of cascading is preferred for this type of counter IC.  Is the functional difference between the two circuits significant enough to warrant concern?
解析：It is important for students to consult the datasheet for the 74HCT163 counter circuit in order to fully understand what is going on in these two cascaded counter circuits.
知识点：数字电路, 计数器, Counter cascading

## kup-02953（计数器）

Consider the following four-bit binary counter integrated circuit (IC).  When clocked by the square wave signal generator, it counts from 0000 to 1111 in sixteen steps and then "recycles" back to 0000 again in a single step:

![figure](figures/02953x01.png)

There are many applications, though, where we do not wish the counter circuit to count all the way up to full count (1111), but rather recycle at some lesser terminal count value.  Take for instance the application of BCD counting: from 0000 to 1001 and back again.  Here is one way to truncate the counting sequence of a binary counter so that it becomes a BCD counter:

![figure](figures/02953x02.png)

Explain how the NAND gate forces this counter to recycle after an output of 1001 instead of counting all the way up to 1111.  (Hint: the reset function of this IC is assumed to be *asynchronous*, meaning the counter output resets to 0000 immediately when the $\overline{RST}$ terminal goes low.)

Also, show how you would modify this circuit to do the same count sequence (BCD) assuming the IC has a *synchronous* reset function, meaning the counter resets to 0000 if $\overline{RST}$ is low *and* the clock input sees a pulse.

答案：A timing diagram is probably the best way to answer this question!  As for the synchronous-reset BCD counter circuit, the only change necessary is a simple wire move (from output $Q_1$ to $Q_0$):

![figure](figures/02953x03.png)
解析：Although both circuits achieve a BCD count sequence, the synchronous-reset circuit is preferred because it completely avoids spurious ("ripple-like") false outputs when recycling.  Be sure to emphasize that the difference between an asynchronous and a synchronous reset function is internal to the IC, and not something the user (you) can change.  For an example of two otherwise identical counters with different reset functions, compare the 74HCT161 (asynchronous) and 74HCT163 (synchronous) four-bit binary counters.
知识点：数字电路, 计数器, Modulus, digital counter

## kup-02954（计数器）

A student wishes to cascade multiple four-bit synchronous counters together.  His first effort looks like this, and it works well as an eight-bit counter:

![figure](figures/02954x01.png)

Encouraged by this success, the student decides to add another four-bit counter to the end to make a twelve-bit counter circuit:

![figure](figures/02954x02.png)

Unfortunately, this arrangement does not work so well.  It seems to work good for the first 241 counts (from 000000000000 to 000011110000), but then the last four bits begin to cycle as quickly as the first four bits, while the middle four bits remain in the 1111 state for 15 additional clock pulses.  Something is definitely very wrong here!

Determine what the problem is, and suggest a remedy for it.  Hint: this situation is very similar to connecting more than two J-K flip-flops together to form a synchronous counter circuit.

答案：The "fix" for this problem is to enable the last (most significant) four-bit counter only when the terminal count (TC) outputs of *both* preceding counter circuits are active.  I will let you figure out the details of this solution for yourself.
解析：The "hint" in this question may give away too much, as the problem is *precisely* identical to the problem encountered with overly simplistic synchronous J-K flip-flop cascades.  What new students tend to overlook is the necessity to enable successive stages only when *all* preceding stages are at their terminal counts.  When you only have two stages (two J-K flip-flops or two IC counters) to deal with, there is only one TC output to be concerned with, and the problem never reveals itself.

Be sure to give your students time and opportunity to present their solutions to this dilemma.  Ask them how they arrived at their solutions, whether by textbook, prior example (with J-K flip-flops), or perhaps sheer brain power.
知识点：数字电路, 计数器, Counter cascading, more than two counter ICs

## kup-02955（计数器）

Some integrated circuit counters come equipped with multiple enable inputs.  A good example of this is the 74HCT163:

![figure](figures/02955x01.png)

In this case, as in others, the two enable inputs are not identical.  Although both must be active for the counter to count, one of the enable inputs does something extra that the other one does not.  This additional function is often referred to as a *look-ahead carry*, provided to simplify cascading of counters.

Explain what "look-ahead carry" means in the context of digital counter circuits, and why it is a useful feature.

答案：The "TE" input not only enables the count sequence, but it also enables the "terminal count" (TC) output which is used to cascade additional counter stages.  This way, multiple synchronous counter stages may be connected together as simply as this:

![figure](figures/02955x02.png)
解析：The important lesson in this question is that synchronous counter circuits with more than two stages need to be configured in such a way that *all* higher-order stages are disabled with the terminal count of the lowest-order stage is inactive.  This ensures a proper binary count sequence throughout the overall counter circuit's range.  Your students should have been introduced to this concept when studying synchronous counter circuits made of individual J-K flip-flops, and it is the same concept here.

Also important here is the realization that some IC counters come equipped with the "look-ahead" feature built in, and students need to know how and why to use this feature.
知识点：数字电路, 计数器, Counter cascading, more than two counter ICs, Look-ahead carry, counter circuit

## kup-02956（计数器）

When counters are used as frequency dividers, they are often drawn as simple boxes with one input and one output each, like this:

![figure](figures/02956x01.png)

Calculate the four output frequencies ($f_{out1}$ through $f_{out4}$) given an input frequency of 1.5 kHz:

- $f_{out1}$ =

- $f_{out2}$ =

- $f_{out3}$ =

- $f_{out4}$ =

答案：- $f_{out1}$ = 150 Hz

- $f_{out2}$ = 25 Hz

- $f_{out3}$ = 12.5 Hz

- $f_{out4}$ = 2.5 Hz

Follow-up question: if the clock frequency for this divider circuit is *exactly* 1.5 kHz, is it possible for the divided frequencies to vary from what is predicted by the modulus values (150 Hz, 25 Hz, 12.5 Hz, and 2.5 Hz)?  Explain why or why not.
解析：The purpose of this question is to introduce students to the schematic convention of counter/dividers as simple boxes with "MOD" specified for each one, and to provide a bit of quantitative analysis (albeit very simple).
知识点：数字电路, 计数器, Frequency division, digital, Modulus, digital counter

## kup-03073（计数器）

When counters are used as frequency dividers, they are often drawn as simple boxes with one input and one output each, like this:

![figure](figures/03073x01.png)

Calculate the four output frequencies ($f_{out1}$ through $f_{out4}$) given an input frequency of 25 kHz:

- $f_{out1}$ =

- $f_{out2}$ =

- $f_{out3}$ =

- $f_{out4}$ =

答案：- $f_{out1}$ = 5 kHz

- $f_{out2}$ = 625 Hz

- $f_{out3}$ = 312.5 Hz

- $f_{out4}$ = 31.25 Hz

Follow-up question: if the clock frequency for this divider circuit is *exactly* 25 kHz, is it possible for the divided frequencies to vary from what is predicted by the modulus values (5 kHz, 625 Hz, 312.5 Hz, and 31.25 Hz)?  Explain why or why not.
解析：The purpose of this question is to introduce students to the schematic convention of counter/dividers as simple boxes with "MOD" specified for each one, and to provide a bit of quantitative analysis (albeit very simple).
知识点：数字电路, 计数器, Frequency division, digital, Modulus, digital counter

## kup-03452（触发器与锁存器）

A common topology for DC-AC power converter circuits uses a pair of transistors to switch DC current through the center-tapped winding of a step-up transformer, like this:

![figure](figures/03452x01.png)

In order for this form of circuit to function properly, the transistor "firing" signals must be precisely synchronized to ensure the two are never turned on simultaneously.  The following schematic diagram shows a circuit to generate the necessary signals:

![figure](figures/03452x02.png)

Explain how this circuit works, and identify the locations of the frequency control and pulse duty-cycle control potentiometers.

答案：A timing diagram is worth a thousand words:

![figure](figures/03452x04.png)

- $V_{ref}$ = DC reference voltage set by duty cycle potentiometer

- $V_{cap}$ = Voltage measured at top terminal of the 555's capacitor

- $V_{comp}$ = Comparator output voltage

- $V_{555(out)}$ = 555 timer output voltage

- $Q$ = Noninverted output of J-K flip-flop

- $\overline{Q}$ = Inverted output of J-K flip-flop

![figure](figures/03452x03.png)

Follow-up question: which direction would you have to move the frequency potentiometer to increase the output frequency of this circuit?  Which direction would you have to move the duty cycle potentiometer to increase that as well?

Challenge question: suppose you were prototyping this circuit without the benefit of an oscilloscope.  How could you test the circuit to ensure the final output pulses to the transistors are never simultaneously in the "high" logic state?  Assume you had a parts assortment complete with light-emitting diodes and other passive components.
解析：This question is an exercise in schematic diagram and timing diagram interpretation.  By the way, I have built and tested this circuit and I can say it works very well.
知识点：数字电路, 触发器与锁存器, Pulse generator circuit for DC-AC power inverter

## kup-03453（触发器与锁存器）

Although the *toggle* function of the J-K flip-flop is one of its most popular uses, this is not the only type of flip-flop capable of performing a toggle function.  Behold the surprisingly versatile D-type flip-flop configured to do the same thing:

![figure](figures/03453x01.png)

Explain how this circuit performs the "toggle" function more commonly associated with J-K flip-flops.

答案：At each clock pulse, the flip-flop must switch to the opposite state because D receives inverted feedback from $\overline{Q}$.
解析：The main purpose of this question is to get students to see that toggling is not the exclusive domain of J-K flip-flops.  This fact may be particularly handy to know if one needs a toggle function in a circuit but only has a D-type flip-flop available, not a J-K flip-flop.
知识点：数字电路, 触发器与锁存器, D-type flip-flop, configured to toggle, Toggle function, D-type flip-flop

## kup-03833（逻辑门与真值表）

One way to think of logic gate types is to consider what input states guarantee a certain output state.  For example, we could describe the function of an AND gate as such:

$$\hbox*Any low input guarantees a low output.*$$

Identify what type of gate is represented by each of the following phrases:

- Any low input guarantees a high output.

- Any high input guarantees a low output.

- Any high input guarantees a high output.

- Any difference in the inputs guarantees a high output.

- Any difference in the inputs guarantees a low output.

Also, explain how this sort of gate identification could be useful in troubleshooting logic gate circuits.

答案：- Any low input guarantees a high output: **NAND** gate.

- Any high input guarantees a low output: **NOR** gate.

- Any high input guarantees a high output: **OR** gate.

- Any difference in the inputs guarantees a high output: **XOR** gate.

- Any difference in the inputs guarantees a low output: **XNOR** gate.
解析：This is a very useful way to think of the different logic gate types, as often you are faced with a choice of which gate type to use for a specific function in a digital circuit based on a requirement cast in these terms ("Any *blank* input guarantees a *blank* output").

For example, we might need a gate to perform a "disable" function for a digital signal:

![figure](figures/03833x01.png)

Considered in terms of what input state forces a low output, the choice to use an AND gate becomes obvious.
知识点：数字电路, 逻辑门与真值表, Truth tables for different gate types

## kup-03834（逻辑门与真值表）

A different way to view the functions of two-input logic gates is to think of them in terms of *signal controllers*, where the status of one input affects how the other input's signal passes through to the output.  The generic schematic diagram for this format is as such:

![figure](figures/03834x01.png)

Identify the types of logic gates which do the following (there is more than one type of gate for each of the following rules!):

- $B = A$ when Control is high

- $B = A$ when Control is low

- $B = \overline{A}$ when Control is high

- $B = \overline{A}$ when Control is low

Also, explain how an understanding of this can be helpful in troubleshooting faulted logic gates.

答案：- $B = A$ when Control is high: **AND** gate and **XNOR** gate.

- $B = A$ when Control is low: **OR** gate and **XOR** gate.

- $B = \overline{A}$ when Control is high: **NAND** gate and **XOR** gate.

- $B = \overline{A}$ when Control is low: **NOR** gate and **XNOR** gate.

Follow-up question: explain why XOR and XNOR gates are so useful as signal controllers.
解析：This is a very useful way to think of the different logic gate types, as it is often required to use a gate as a controlled buffer or controlled inverter.
知识点：数字电路, 逻辑门与真值表, Truth tables for different gate types

## kup-03894（触发器与锁存器）

Predict how the operation of this sound-activated lamp circuit will be affected as a result of the following faults.  Consider each fault independently (i.e. one at a time, no multiple faults):

![figure](figures/03894x01.png)

- Resistor $R_1$ fails open:

- Resistor $R_3$ fails open:

- Diode $D_1$ fails open:

- Transistor $Q_2$ fails shorted between collector and emitter:

- Solder bridge past resistor $R_5$:

For each of these conditions, explain *why* the resulting effects will occur.

答案：- Resistor $R_1$ fails open: *Lamp status does not change.*

- Resistor $R_3$ fails open: *Lamp status does not change.*

- Diode $D_1$ fails open: *Circuit works fine for a few cycles, then fails with the lamp either remaining on or remaining off (due to failed transistor $Q_2$).*

- Transistor $Q_2$ fails shorted between collector and emitter: *Lamp remains on.*

- Solder bridge past resistor $R_5$: *Possible failure of flip-flop $U_2$ or transistor $Q_2$ after extended periods of time with the lamp on.*
解析：The purpose of this question is to approach the domain of circuit troubleshooting from a perspective of knowing what the fault is, rather than only knowing what the symptoms are.  Although this is not necessarily a realistic perspective, it helps students build the foundational knowledge necessary to diagnose a faulted circuit from empirical data.  Questions such as this should be followed (eventually) by other questions asking students to identify likely faults based on measurements.
知识点：数字电路, 触发器与锁存器, Troubleshooting, predicting effects of fault in sound-controlled lamp circuit

## kup-03895（触发器与锁存器）

Identify at least one component fault that would cause the flip-flop to indicate "clockwise" all the time, regardless of encoder motion:

![figure](figures/03895x01.png)

For each of your proposed faults, explain *why* it will cause the described problem.

答案：- Phototransistor $Q_1$ failed shorted.

- Resistor $R_2$ failed open.

- Flipflop $U_1$ output failed high.

Follow-up question: explain why the presence of ambient light near the phototransistors could also cause this problem to occur.
解析：Be sure to discuss with your students the reasons why their proposed faults would cause the stated problem.
知识点：数字电路, 触发器与锁存器, Troubleshooting, rotary encoder direction detector circuit

## kup-03897（计数器）

Identify a single fault that would allow this synchronous counter circuit to count up on demand, but not down:

![figure](figures/03897x01.png)

Explain *why* your proposed fault would cause the problem.

答案：Two possibilities are immediately apparent: inverter $U_5$ has a failed-low output, or flip-flop $U_1$ has a failed-low $\overline{Q}$ output.
解析：Discuss the merit of all faults proposed in answer to this question with your students.  Ask them to explain the reasoning behind their answers, and use this as an opportunity to correct conceptual errors about the operation of this circuit.
知识点：数字电路, 计数器, Troubleshooting, synchronous counter circuit

## kup-03901（计数器）

A student builds a four-bit asynchronous *up* counter out of individual J-K flip-flops, but is dissatisfied with its performance:

![figure](figures/03901x01.png)

Although the counting sequence is proper, the circuit usually does not begin counting from `0000` at power-up.  The fact that the circuit counts correctly suggests that there is nothing failed or mis-wired, so what could possibly be wrong?

答案：The flip-flops' initial states at power-up are essentially random because they are subject to internal *race conditions* between the constituent gates.  What is needed is some form of *automatic reset* to force all flip-flops to the reset state at power-up.
解析：This is a very practical issue for state-machine circuits: making sure the circuit begins in the desired state rather than in some random condition.
知识点：数字电路, 计数器, Automatic reset, for counter circuit

## kup-03902（计数器）

The following RC circuit constitutes an *automatic reset* network for the counter.  At power-up, it resets the counter to `0000`, then allows it to count normally:

![figure](figures/03902x01.png)

Predict how the operation of this automatic reset circuit will be affected as a result of the following faults.  Consider each fault independently (i.e. one at a time, no multiple faults):

- Resistor $R_1$ fails open:

- Resistor $R_2$ fails open:

- Resistor $R_3$ fails open:

- Capacitor $C_1$ fails shorted:

For each of these conditions, explain *why* the resulting effects will occur.

答案：- Resistor $R_1$ fails open: *Counter may not reset at power-up.*

- Resistor $R_2$ fails open: *Counter will not count, output stuck at `0000`.*

- Resistor $R_3$ fails open: *Counter will not count, output stuck at `0000`.*

- Capacitor $C_1$ fails shorted: *Counter will not count, output stuck at `0000`.*

Follow-up question: suggest some reasonable values for the three resistors and the capacitor.
解析：The purpose of this question is to approach the domain of circuit troubleshooting from a perspective of knowing what the fault is, rather than only knowing what the symptoms are.  Although this is not necessarily a realistic perspective, it helps students build the foundational knowledge necessary to diagnose a faulted circuit from empirical data.  Questions such as this should be followed (eventually) by other questions asking students to identify likely faults based on measurements.
知识点：数字电路, 计数器, Troubleshooting, automatic reset circuit for digital counter

## kup-03903（计数器）

A student is trying to get a 74HC192 up/down counter to function.  However, it is simply not cooperating:

![figure](figures/03903x01.png)

Determine what the student is doing wrong with this 74HC192, and then correct the schematic diagram.

答案：Did you think I was just going to give the answer away here?  Consult a datasheet for the 74HC192 to see for yourself!
解析：The point of this question is to have students research a datasheet to figure out the necessary conditions for making a digital IC perform as it should.  This is *extremely* important for students to get into the habit of doing, as it will save them much trouble as technicians!
知识点：数字电路, 计数器, Troubleshooting, counter circuit

## kup-03907（计数器）

This Johnson counter circuit is special.  It outputs three square-wave signals, shifted 120$^{o}$ from one another:

![figure](figures/03907x01.png)

Suppose the middle flip-flop's $Q$ output fails in the "high" state.  Plot the new output waveforms for signals **A**, **B**, and **C**.  Assume all $Q$ outputs begin in the "low" state (except for the middle flip-flop, of course):

![figure](figures/03907x02.png)

答案：![figure](figures/03907x03.png)
解析：The purpose of this question is to approach the domain of circuit troubleshooting from a perspective of knowing what the fault is, rather than only knowing what the symptoms are.  Although this is not necessarily a realistic perspective, it helps students build the foundational knowledge necessary to diagnose a faulted circuit from empirical data.  Questions such as this should be followed (eventually) by other questions asking students to identify likely faults based on measurements.
知识点：数字电路, 计数器, Troubleshooting, predicting effects of fault in Johnson counter circuit

## kup-03908（计数器）

A technician is trying to build a timer project using a set of cascaded counters, each one connected to its own 7-segment decoder and display:

![figure](figures/03908x01.png)

The technician was trying to troubleshoot this circuit, but left without finishing the job.  You were sent to finish the work, having only been told that the timer circuit "has some sort of problem."  Your first step is to start the 1 Hz clock and watch the timing sequence, and after a few minutes of time you fail to notice anything out of the ordinary.

Now, you could sit there for a whole hour and watch the count sequence, but that might take a long time before anything unusual appears for you to see.  Devise a test procedure that will allow you to pinpoint problems at a much faster rate.

答案：Disconnect the 1 Hz clock pulse generator and re-connect the counter input to a square-wave signal generator of variable frequency.  This will speed up the counting sequence and allow you to see what the problem is much faster!

Follow-up question: suppose you did this and found no problem at all.  What would you suspect next as a possible source of trouble that could cause the timer circuit to time incorrectly?
解析：Connecting a faulty circuit to a different input signal than what it normally runs at is an excellent way to explore faults.  However, it should be noted that some faults may go undetected using this technique, because you have altered the circuit in the process.
知识点：数字电路, 计数器, Troubleshooting, digital clock frequency divider circuit

## kup-03982（布尔代数）

The equivalence between NAND gates and Negative-OR gates is something easily verified by an examination of these two gates' respective truth tables, and is often a starting-point for learning about DeMorgan's Theorem:

![figure](figures/03982x01.png)

A lesser-known fact is how the equivalence between NAND and Negative-OR gates may be transformed to express an equivalence between two other types of gates, shown here:

![figure](figures/03982x02.png)

Another example is shown here:

![figure](figures/03982x03.png)

Explain how the first equivalence (between the NAND and the Negative-OR gate) was transformed into the latter two equivalences, both in terms of the gate symbols and their respective Boolean expressions.  In other words, explain *how* we can derive the last two examples by manipulating the first example.

答案：This is a lot like algebraically manipulating equations: doing the exact same thing to both sides of an equation to arrive at a new equation that is more useful to us.  I'll let you figure out the details of how this is done.
解析：This question is a precursor to having students create combinational gate circuits using nothing but NAND or NOR gates.
知识点：数字电路, 布尔代数, Boolean algebra, DeMorgan's Theorem

## kup-03983（布尔代数）

Suppose we wished to have an AND gate for some logic purpose, but did not have any AND gates on hand.  Instead, we only had NOR gates in our parts collection.  Draw a diagram whereby multiple NOR gates are connected together to form an AND gate.

答案：I'll let you figure this one out on your own!
知识点：数字电路, 布尔代数, Boolean algebra, DeMorgan's Theorem, NOR gate universality

## kup-04048（计数器）

Explain the difference between a *synchronous* counter and an *asynchronous* counter circuit.

答案：A "synchronous" counter circuit's flip-flops are clocked simultaneously, while each of the "asynchronous" counter circuit's flip-flops is clocked by the output of the preceding flip-flop.
解析：Ask your students to discuss what advantages, if any, one of these counter circuit types may have over the other.
知识点：数字电路, 计数器, Asynchronous counters versus synchronous counters, Counter circuits, synchronous versus asynchronous, Synchronous counters versus asynchronous counters

## kup-04050（计数器）

Complete a timing diagram for this circuit, and determine its direction of count, and also whether it is a *synchronous* counter or an *asynchronous* counter:

$$

![figure](figures/04050x01.png)

![figure](figures/04050x02.png)

$$

答案：This is a *synchronous* "up" counter.

![figure](figures/04050x03.png)
解析："Walk" through the timing diagram given in the answer, and have students explain how the logic states correspond to a two-bit binary counting sequence.
知识点：数字电路, 计数器, Counter, synchronous

## kup-04051（计数器）

Complete a timing diagram for this circuit, and determine its direction of count, and also whether it is a *synchronous* counter or an *asynchronous* counter:

$$

![figure](figures/04051x01.png)

![figure](figures/04051x02.png)

$$

答案：This is an *asynchronous* "up" counter.

![figure](figures/04051x03.png)
解析："Walk" through the timing diagram given in the answer, and have students explain how the logic states correspond to a two-bit binary counting sequence.
知识点：数字电路, 计数器, Counter, asynchronous

## kup-04052（计数器）

Complete a timing diagram for this circuit, and determine its direction of count, and also whether it is a *synchronous* counter or an *asynchronous* counter:

$$

![figure](figures/04052x01.png)

![figure](figures/04052x02.png)

$$

答案：This is an *asynchronous* "down" counter.
解析："Walk" through the timing diagram given in the answer, and have students explain how the logic states correspond to a two-bit binary counting sequence.
知识点：数字电路, 计数器, Counter, asynchronous

