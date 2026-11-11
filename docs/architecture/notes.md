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



## Line of thinking

1. First I though about what kind of system I wanted to implement

  - The literature told me that I was looking in the wrong way [A Survey on Load Testing of Large Scale Systems]
  - I, as well as many others do, mixed load testing with performance testing
    - [Use the definition of Load Testing in provided in the paper]
    - [Use the definition of Performance Testing provided in the paper]
    - Since the main subject is Concurrency and Paralelism I thought it more interesting to explore Performance testing, but that meant that I would have to change the literature I was working with and rethink the way I was going to approach the development of the system
  - This meant that I had a big gap in literature, I had a lot of references as a good reference to benchmarking concurrency primitives such as Threads and Coroutines but I had little to no literature regarding performance testing
  - I found out there is very little literature on designing performance testers, although there was an important reference that ultimately guided the experiment [Open or Closed a Cautionary Tale]. 

2. Designing the experiment

  2.1 Reproducibility
  - My biggest worry was reproducibility, so I created a gradle project since it would help a lot with controlling dependencies and JVM flags
    - There are a lot of references [PerformanceOptimizationOfLargeScaleAndroid...] [StatisticallyRigorousJava][ComparisonOfStructuredConcurrency]
    that included great insight in how to ensure a reproducible design.
    - Key takeaways were:
      - Defining Garbage Collector
      - Heap Size
      - Enforce GC run before the benchmark starts
      - Keep JVM implementations
      - Use the same Compiler versions
      - Use the same jdk
      - Include scripts that ensure the same conditions are always met before running the experiment
    
3. Designing the system

  - There was little literature on designing performance testing systems and state of the art performance testing tools such as Vegeta, k6, JMeter or Locust are lacking design documentation. We believe that this is due to many limitations [Treadmill: Attributing the Source of Tail Latencythrough Precise Load Testing and Statistical Inference] and it seems to be that the most widely adopted solution is distributing the load testing system.

  - Through [Open or Closed a Cautionary Tale] we adopted an open system. There are clear bottlenecks that would make this experiment outright uninteresting if we were to adopt a closed system.
    - A closed system usually waits to send a new request before each client is answered, quickly capping throughput analysis
    - In an open system, the testing sistem keeps making calls to the system in test without waiting for the system in test's answer
  - We opted for the second approach and we opted to mock the system in test. It would be hard to understand where the bottleneck would be on a complex system that we don't own, with the added complexity of having to deploy it aswel, it would be hard to tell where the real bottleneck is, in the system in test, in it's OS, or in the testing system's design, or the OS's socket managment...

  - We then had to opt for a tradeoff in peformance and reproducibility. We thought generating requests previously and a sign a thread an index of where it should collect the requests, but the bottleneck moved to the database

  - We opted to generate the requests through a seed. This however proves to be a problem since Random() is not thread we couldn't simply share a Random or protect it with locks (we would have a clear bottleneck)

  - We had to tradeoff reproducibility by providing a seed for each thread generated through a single "mother" seed. It was crucial that different threads had different seeds because the response time varies according to the type of the request. If all requests were the same then all measured values would be biased. So we had to tradeoff reproducibility for performance, but we believe this method will still ensure enough reproducibility.

  - Designing these system's proved to be not trivial and at the momment we have a single implementation of master/worker + coroutines, we believe porting this solution to use other concurrency primitives might be trivial, since the overall design is the real challenge

4. What is still left to do 

- We still have to complete the fork/join implementation
- complete the bash scripts that will run the tests and generate the data
- develop the python scripts that will process the data
- develop the python scripts that will help visualize the data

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
