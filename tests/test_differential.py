"""Differential tests: the C/C++ interpreter must print exactly what
real gcc/g++ binaries print for programs inside the supported subset.
Skipped when gcc/g++ are not installed."""

import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import compile_source

C_PROGRAM = r'''
#include <stdio.h>
int g = 3;
int sq(int x) { return x * x; }
int gcd(int a, int b) { return b == 0 ? a : gcd(b, a % b); }
void fill(int a[], int n) { for (int i = 0; i < n; i++) a[i] = i * i; }
int main() {
    int a = -17, b = 5;
    printf("%d %d %d %d\n", a / b, a % b, -a / b, a % -b);
    printf("%5.2f|%-6d|%06d|%x|%X|%o|%c|%%|%e\n", 3.14159, 42, 42, 255, 255, 8, 65, 12345.678);
    unsigned int u = 0; u = u - 1; printf("%u\n", u);
    char c = 'A' + 2; printf("%c %d\n", c, c);
    int arr[10]; fill(arr, 10);
    int s = 0; for (int i = 0; i < 10; i++) { if (i % 3 == 0) continue; s += arr[i]; }
    printf("%d\n", s);
    int i = 0, j = 10; while (i < j) { i += 2; j--; } printf("%d %d\n", i, j);
    int x = 5; int y = x++; y += ++x; printf("%d %d\n", x, y);
    printf("%d %d %d\n", 7 & 3, 7 | 8, 7 ^ 2);
    printf("%d %d\n", 1 << 10, -16 >> 2);
    printf("%d\n", gcd(1071, 462));
    double d = 10 / 4; printf("%.2f %.2f\n", d, 10 / 4.0);
    int k = 0; do { k += 3; } while (k < 10); printf("%d\n", k);
    switch (g) { case 1: printf("one\n"); break; case 3: printf("three\n"); case 4: printf("four\n"); break; default: printf("def\n"); }
    long big = 100000; big = big * big; printf("%ld\n", big);
    int ov = 2000000000; ov = ov + ov; printf("%d\n", ov);
    printf("%d %d\n", sq(g), (int)3.99);
    char name[] = "hello"; name[0] = 'H'; printf("%s %d\n", name, (int)sizeof(name));
    printf("%d\n", !0 + !5);
    int t = 3; t *= 4; t -= 2; t /= 3; t %= 2; printf("%d\n", t);
    printf("%.3f\n", 1.0 / 3);
    return 0;
}
'''

CPP_PROGRAM = r'''
#include <iostream>
#include <string>
using namespace std;
int fact(int n) { return n <= 1 ? 1 : n * fact(n - 1); }
int main() {
    string s = "ab";
    s = s + "cd";
    cout << s << " " << fact(10) << endl;
    double d = 2.5;
    cout << d * 2 << " " << 7 / 2 << " " << 7.0 / 2 << endl;
    bool b = 3 > 2;
    cout << b << " " << (1 == 2) << endl;
    char c = 'z';
    cout << c << endl;
    int a[4] = {9, 8, 7, 6};
    for (int i = 3; i >= 0; i--) cout << a[i] << (i ? "," : "\n");
    int n = 0;
    while (true) { n++; if (n > 4) break; }
    cout << "n=" << n << '\n';
    cout << 0.1 + 0.2 << " " << 100.0 << " " << 1e10 << " " << 1.0 / 3 << endl;
    return 0;
}
'''


class DifferentialTests(unittest.TestCase):
    def check(self, language, source, compiler, ext):
        if not shutil.which(compiler):
            self.skipTest(f"{compiler} not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, f"prog.{ext}")
            exe = os.path.join(tmp, "prog")
            with open(path, "w") as f:
                f.write(source)
            subprocess.run([compiler, "-w", "-o", exe, path], check=True)
            expected = subprocess.run([exe], capture_output=True, text=True, timeout=10).stdout
        _, execution, log = compile_source(language, source)
        self.assertEqual("success", execution.status, execution.stderr or log)
        self.assertEqual(expected.splitlines(), execution.stdout.splitlines())

    def test_c_matches_gcc(self):
        self.check("C", C_PROGRAM, "gcc", "c")

    def test_cpp_matches_gpp(self):
        self.check("C++", CPP_PROGRAM, "g++", "cpp")


if __name__ == "__main__":
    unittest.main()
