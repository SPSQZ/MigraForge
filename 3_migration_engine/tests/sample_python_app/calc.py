def fib(n: int) -> int:
    if n < 2:
        return n
    return fib(n - 1) + fib(n - 2)


def add(a: int, b: int) -> int:
    return a + b


def factorial(n: int) -> int:
    if n <= 1:
        return 1
    return n * factorial(n - 1)
