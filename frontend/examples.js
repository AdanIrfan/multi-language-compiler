// Starter templates. Every example is real source code that the backend
// compiles and runs; `stdin` is pre-filled into the input panel.

export const LANGUAGES = {
  C: { id: "C", label: "C", file: "main.c", comment: "//", highlighter: "c" },
  "C++": { id: "C++", label: "C++", file: "main.cpp", comment: "//", highlighter: "cpp" },
  Python: { id: "Python", label: "Python", file: "main.py", comment: "#", highlighter: "python" },
};

export const EXAMPLES = {
  C: [
    {
      id: "starter",
      title: "Starter: sum of two numbers",
      code: `#include <stdio.h>

int main() {
    int x = 10;
    int y = 5;
    printf("Sum: %d\\n", x + y);
    return 0;
}
`,
    },
    {
      id: "hello",
      title: "Hello, World!",
      code: `#include <stdio.h>

int main() {
    printf("Hello, World!\\n");
    return 0;
}
`,
    },
    {
      id: "control",
      title: "Conditionals & loops",
      code: `#include <stdio.h>

int main() {
    for (int i = 1; i <= 15; i++) {
        if (i % 15 == 0) {
            printf("FizzBuzz\\n");
        } else if (i % 3 == 0) {
            printf("Fizz\\n");
        } else if (i % 5 == 0) {
            printf("Buzz\\n");
        } else {
            printf("%d\\n", i);
        }
    }
    return 0;
}
`,
    },
    {
      id: "functions",
      title: "Functions & recursion",
      code: `#include <stdio.h>

int factorial(int n) {
    if (n <= 1) return 1;
    return n * factorial(n - 1);
}

int main() {
    for (int i = 1; i <= 6; i++) {
        printf("%d! = %d\\n", i, factorial(i));
    }
    return 0;
}
`,
    },
    {
      id: "arrays",
      title: "Arrays: average & maximum",
      code: `#include <stdio.h>

int main() {
    int scores[6] = {72, 95, 61, 88, 79, 90};
    int total = 0;
    int best = scores[0];

    for (int i = 0; i < 6; i++) {
        total += scores[i];
        if (scores[i] > best) best = scores[i];
    }
    printf("Average: %.2f\\n", total / 6.0);
    printf("Maximum: %d\\n", best);
    return 0;
}
`,
    },
    {
      id: "input",
      title: "User input with scanf",
      stdin: "Ada 36\n",
      code: `#include <stdio.h>

int main() {
    char name[32];
    int age;

    printf("Enter your name and age: ");
    scanf("%s %d", name, &age);
    printf("\\nHello, %s! Next year you will be %d.\\n", name, age + 1);
    return 0;
}
`,
    },
    {
      id: "error",
      title: "Compile error demo",
      code: `#include <stdio.h>

int main() {
    int total = 10
    printf("%d\\n", totl);
    return 0;
}
`,
    },
  ],
  "C++": [
    {
      id: "starter",
      title: "Starter: product of two numbers",
      code: `#include <iostream>
using namespace std;

int main() {
    int a = 12;
    int b = 8;
    cout << "Product: " << a * b << endl;
    return 0;
}
`,
    },
    {
      id: "hello",
      title: "Hello, World!",
      code: `#include <iostream>

int main() {
    std::cout << "Hello, World!" << std::endl;
    return 0;
}
`,
    },
    {
      id: "control",
      title: "Conditionals & loops",
      code: `#include <iostream>
using namespace std;

int main() {
    int n = 27;
    int steps = 0;

    while (n != 1) {
        if (n % 2 == 0) {
            n = n / 2;
        } else {
            n = 3 * n + 1;
        }
        steps++;
    }
    cout << "Collatz(27) reaches 1 in " << steps << " steps" << endl;
    return 0;
}
`,
    },
    {
      id: "functions",
      title: "Functions: primes",
      code: `#include <iostream>
using namespace std;

bool isPrime(int n) {
    if (n < 2) return false;
    for (int d = 2; d * d <= n; d++) {
        if (n % d == 0) return false;
    }
    return true;
}

int main() {
    cout << "Primes below 50:";
    for (int i = 2; i < 50; i++) {
        if (isPrime(i)) cout << " " << i;
    }
    cout << endl;
    return 0;
}
`,
    },
    {
      id: "arrays",
      title: "Arrays: bubble sort",
      code: `#include <iostream>
using namespace std;

int main() {
    int a[7] = {29, 4, 17, 8, 42, 15, 1};
    int n = 7;

    for (int i = 0; i < n - 1; i++) {
        for (int j = 0; j < n - 1 - i; j++) {
            if (a[j] > a[j + 1]) {
                int tmp = a[j];
                a[j] = a[j + 1];
                a[j + 1] = tmp;
            }
        }
    }
    for (int i = 0; i < n; i++) cout << a[i] << " ";
    cout << endl;
    return 0;
}
`,
    },
    {
      id: "input",
      title: "User input with cin",
      stdin: "Grace\n3 4\n",
      code: `#include <iostream>
#include <string>
using namespace std;

int main() {
    string name;
    int w, h;

    cin >> name >> w >> h;
    cout << "Hi " << name << ", the area of a " << w << "x" << h
         << " rectangle is " << w * h << endl;
    return 0;
}
`,
    },
    {
      id: "error",
      title: "Runtime error demo",
      code: `#include <iostream>
using namespace std;

int main() {
    int values[3] = {1, 2, 3};
    for (int i = 0; i <= 3; i++) {
        cout << values[i] << endl;
    }
    return 0;
}
`,
    },
  ],
  Python: [
    {
      id: "starter",
      title: "Starter: greetings",
      code: `def greet(name):
    return "Hello, " + name + "!"


for item in ["Alice", "Bob", "Charlie"]:
    print(greet(item))
`,
    },
    {
      id: "hello",
      title: "Hello, World!",
      code: `print("Hello, World!")
`,
    },
    {
      id: "control",
      title: "Conditionals & loops",
      code: `for n in range(1, 16):
    if n % 15 == 0:
        print("FizzBuzz")
    elif n % 3 == 0:
        print("Fizz")
    elif n % 5 == 0:
        print("Buzz")
    else:
        print(n)
`,
    },
    {
      id: "functions",
      title: "Functions & recursion",
      code: `def fib(n):
    return n if n < 2 else fib(n - 1) + fib(n - 2)


squares = [x ** 2 for x in range(1, 6)]
print("Squares:", squares)
print("Fibonacci:", [fib(i) for i in range(10)])
`,
    },
    {
      id: "collections",
      title: "Lists & dictionaries",
      code: `words = "the quick brown fox jumps over the lazy dog the end".split()
counts = {}
for word in words:
    counts[word] = counts.get(word, 0) + 1

top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
for word, count in top:
    print(f"{word:>6}: {count}")
`,
    },
    {
      id: "input",
      title: "User input with input()",
      stdin: "Linus\n1991\n",
      code: `name = input("Your name: ")
year = int(input("Birth year: "))
print()
print(f"Hello {name}, you turn {2026 - year} this year.")
`,
    },
    {
      id: "error",
      title: "Runtime error demo",
      code: `def average(values):
    return sum(values) / len(values)


print(average([4, 8, 15]))
print(average([]))
`,
    },
  ],
};
