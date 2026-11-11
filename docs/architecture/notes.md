# Notes

## Performance Testing

- Performance testing is different from load testing (A Comprehensive Review of Performance Testing
Methodologies and Best Practices: Software Quality
Engineering)

- We're doing a performance tester, not a load tester

### Questions

#### Open or Closed Desing

- Open or Closed Design? [paper](https://www.usenix.org/legacy/events/nsdi06/tech/full_papers/schroeder/schroeder.pdf)
    - Close System Model: New Job Arrivals are only triggered by job completions
    - Close System Model: New Jobs Arrivals are independent of job completions
    - It seems that closed model is more common than open model

We'll pick an open model because we're trying to measure maximum throughput aswel.

- A closed model would bottleneck the system for the number of users and their think time, more realistic for a service-to-service client with a fixed connection pool -> This model flatters the server being tested (since the real bottleneck is in the testing system)
- A Partly open model seems interesting but it models more closely a Web/mobile app where users do a couple of calls and leave
- An Open model models more closely a public API where clients do a request and leave and there might be many concurrent calls. This seems to be where performance is most critical "We want to handle as many concurrent calls as possible"

Since we have to implement multiple concurrency models aswel, it makes sense to opt for a single model, a real performance testing system would support all three.

According to the [paper](https://www.usenix.org/legacy/events/nsdi06/tech/full_papers/schroeder/schroeder.pdf) this will heavily influence which concurrency model is most effective and this HAS to be stated in the conclusions, I also believe this will significantly influence which concurrency model is best.

#### What will be recorder per perfomance run

What is it that the performance tester must record?

- It needs to record mean/median/stdrd dev. response time
- percentiles p90 e p95 of response time
- number of requests sent
- mean/median/strd dev. response time per type of request
- number of successful requests
- number of unsuccessful requests
  - number of retries
- number of lost requests (to the network)
- data sent (bytes/sec)
- data received (bytes/sec)

## How to Run the Tests

- Ensure to populate the database with Requests (run populateDb.kts)

### What has to be reported for each run

- parameters (req/sec)
- flags
- concurrency primitives; concurrency model

### The workload

- Since we're talking about an API exposed to the public

### JVM considerations

- Before any run, run the GC!
- Keep the same jvm flags, same input and same heap size

### Other

- Report offered and achieved (real) throughput
- Ensure a "realistic workload"
  - different payloads with diferent sizes
- Since we're mocking the server's responses we won't take into account a lot of factors that we would need to in a real environment.
  - Session scripts

------------------------------------------------------

## Load Testing (deprecated)

### Questions_

- How is a proper load test designed?
  - Designing realistic loads?
  - Designing fault-enducing loads
    (likely to expose load related problems)
        - Using reduction techniques?
- How is load testing executed?
- How is the result of a load test analyzed?

### Setup

What is Load Testing?

- We're actually going to do Performance Testing

What is Performance Testing?
