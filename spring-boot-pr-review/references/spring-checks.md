# Spring checks

Easy-to-miss leads. Confirm each against the project's code and version.

**Transactions and proxies**
- Calls through `this` skip `@Transactional`, `@Async`, `@Cacheable` and `@PreAuthorize`.
- Checked exceptions commit by default; caught ones can commit partial work.
- HTTP calls or messages inside a transaction hold a connection and can't be rolled back.

**JPA**
- Lazy associations read in loops, mappers or JSON; unbounded `findAll()`.
- Collection fetch joins with `Pageable` can page in memory.
- `save()` on a detached object writes back stale data. Read-then-write needs `@Version`,
  a lock or an atomic update; check-then-insert needs a unique constraint.
- Lombok `@Data` on entities; `CascadeType.REMOVE` on shared rows; ordinal enums.

**Web and security**
- Request bodies without `@Valid`; requests bound straight to entities.
- IDs from the request used without an ownership or tenant check.
- Security rules in the wrong order; paths that don't match the real URLs; services that
  now need a token but whose callers, health checks or monitoring don't send one.
- User input in queries, file paths or outgoing URLs; secrets in code or logs.

**Configuration and operations**
- YAML keys moved by an indentation change; properties missing from a profile, Docker or
  test configuration; test files that replace the main `application.yml`.
- `@Scheduled` running on every instance; outbound calls without timeouts.

**Migrations and upgrades**
- Edited migrations that were already applied; required columns without a backfill; column
  drops while old code is running; entity changes without a migration.
- Boot 3: `javax.*` to `jakarta.*`. Boot 4: Jackson 3 (`tools.jackson.*`), and
  `@MockitoBean` replaces `@MockBean`. Check the migration guide before reporting.

**Tests**
- Mocked repositories don't prove that queries or callbacks work. `@Transactional` tests
  may never flush. H2 can hide production database problems.
