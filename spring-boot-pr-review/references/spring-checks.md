# Spring checks

These are leads to investigate, not findings by themselves. Confirm each against
the project's code and version.

Contents: [Transactions and proxies](#transactions-and-proxies) ·
[JPA and Hibernate](#jpa-and-hibernate) · [Web and validation](#web-and-validation) ·
[Security](#security) · [Beans and concurrency](#beans-and-concurrency) ·
[Outbound calls and messaging](#outbound-calls-and-messaging) ·
[Configuration](#configuration) · [Migrations](#migrations) ·
[Upgrades](#upgrades) · [Tests](#tests)

## Transactions and proxies

- `@Transactional`, `@Async`, `@Cacheable`, `@Retryable` and `@PreAuthorize` normally
  work through a proxy. Calling such a method from the same object (`this.save()`)
  skips the annotation. Private methods can't be intercepted, nor can final methods
  with class-based proxies.
- By default a transaction rolls back on `RuntimeException` and `Error`, but commits on
  checked exceptions. Check for project-wide rollback settings first.
- Catching an exception inside the transaction can commit partial work. Catching one
  from an inner `REQUIRED` transaction can end in `UnexpectedRollbackException`.
- HTTP calls inside a transaction hold a database connection while waiting, and can't be
  rolled back. The same goes for emails and messages. Consider an after-commit listener
  or an outbox.
- `REQUIRES_NEW` uses a second connection while the first is held, which can exhaust a
  small pool.
- Imperative transactions are bound to a thread, so work given to `@Async`, an executor
  or a parallel stream doesn't join them.

## JPA and Hibernate

- N+1: a lazy association read in a loop, a mapper or JSON serialization. Look for a
  fetch join, `@EntityGraph`, batch fetching or a projection.
- A collection fetch join combined with `Pageable` can make Hibernate page in memory.
- `@ManyToOne` and `@OneToOne` are eager by default.
- Unbounded `findAll()`, or filtering in Java what the database could filter.
- Lazy access outside a session throws `LazyInitializationException`.
- Bulk `@Modifying` queries bypass the persistence context, so loaded entities go stale.
  They also skip entity callbacks and version checks.
- Read-then-write without `@Version`, a lock or an atomic update can lose updates.
- "Check it doesn't exist, then insert" is a race without a unique constraint.
- Lombok `@Data` on entities: generated `equals`, `hashCode` and `toString` can load lazy
  associations, recurse, or change after the ID is assigned.
- `CascadeType.REMOVE` or `ALL` on a many-to-many or `@ManyToOne` can delete shared rows.
- `@Enumerated` without `STRING` stores positions by default, so reordering corrupts meaning.

## Web and validation

- Constraints on a request body do nothing without `@Valid` or `@Validated` on the
  parameter. Nested objects need `@Valid` on the field too.
- Validation annotations need a provider, usually `spring-boot-starter-validation`.
- Binding a request straight to an entity lets clients set fields such as `role` or
  `ownerId`. Returning an entity can expose private fields.
- Unlimited page sizes, uploads or list inputs.
- Wrong status codes, or exception messages, SQL or stack traces sent to clients.
- Removed or renamed response fields, and newly required inputs, break existing clients.
- Blocking calls on a WebFlux event loop.

## Security

- Being logged in is not enough: verify the caller may access *this* record. Look for IDs
  from the request that are used without an ownership or tenant check.
- In `SecurityFilterChain`, the first matching rule wins, so a broad `permitAll()` can hide
  later rules. Check new endpoints against the existing chain.
- `@PreAuthorize` needs `@EnableMethodSecurity`.
- Disabling CSRF is usually fine for stateless APIs using an `Authorization` header, but
  risky when browsers authenticate with cookies.
- Input concatenated into JPQL, SQL, SpEL, shell commands or file paths. Bind parameters
  can't protect sort columns or table names; those need an allowlist.
- Server-side requests to user-supplied URLs (SSRF).
- Credentialed CORS with overly broad origin patterns.
- Actuator endpoints such as `env` or `heapdump` exposed without protection.
- Secrets or personal data in source, logs, `toString()` or error responses.
- JWTs decoded without checking signature, expiry, and issuer or audience as needed.

## Beans and concurrency

- Beans are singletons by default, so mutable fields are shared by all requests.
- Prefer constructor injection. Report field injection only if a team rule covers it or it
  causes a concrete problem.
- `@Async` needs `@EnableAsync`. Exceptions from `void` async methods don't reach the caller.
  Check executor queue limits, and whether security or MDC context is needed.
- `@Scheduled` runs on every application instance. Check for duplicate work and overlap.
- `ThreadLocal` values that are never cleared leak between requests on pooled threads.

## Outbound calls and messaging

- Missing connect and read timeouts. Defaults vary by client and version, so check them.
- Retrying operations that aren't idempotent, or retrying without limits and backoff.
- Error statuses and empty bodies that aren't handled.
- Consumers that aren't safe when a message is delivered twice, or that acknowledge before
  the work is durable.

## Configuration

- `ddl-auto` set to `update`, `create` or `create-drop` for production.
- New required properties missing from some environments or undocumented.
- Constraints on `@ConfigurationProperties` need `@Validated` on the class.
- `spring.jpa.open-in-view` is on by default in servlet apps and can hide lazy loading
  during rendering.
- Debug or SQL parameter logging enabled in production.

## Migrations

- Editing a Flyway or Liquibase migration that has already been applied; add a new one.
- Adding a required column to a populated table without a default or backfill.
- Dropping or renaming a column while the old application version is still running.
- Index creation or table rewrites that lock large tables.
- Entity changes with no matching migration.

## Upgrades

Check the official migration guide before reporting version-specific problems.

- **Boot 3:** Java 17+, and Jakarta EE packages moved from `javax.*` to `jakarta.*`.
  Packages belonging to the JDK, such as `javax.sql`, did not move. Trailing slashes no
  longer match by default.
- **Boot 4:** Jackson 3 is the default and mostly uses `tools.jackson.*`, while its
  annotations stay in `com.fasterxml.jackson.annotation`. `@MockBean` and `@SpyBean` are
  replaced by `@MockitoBean` and `@MockitoSpyBean`.
- Hard-coded versions that override Boot's dependency management.

## Tests

- Changed behaviour, failure paths and authorization rules without a test.
- `@Transactional` tests roll back and may never flush, hiding constraint errors and
  commit-time behaviour.
- H2 tests may not reveal problems with the production database.
- Mocking the repository can't prove a query works; use `@DataJpaTest`, ideally with
  Testcontainers.
- Assertions that would still pass if the change were reverted.
