import datetime
import sys


def log(s):
    # Progress goes to stderr so command stdout stays a JSON document or one
    # PASS/WROTE line as the CLI contract promises.
    line = "[{}] {}".format(datetime.datetime.now(), s)
    print(line, file=sys.stderr)

    with open("amonet.log", "a") as fout:
        fout.write(line + "\n")
