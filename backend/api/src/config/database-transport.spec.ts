import { databaseConnection } from '../database/data-source';
it('allows plaintext only on explicitly enabled loopback test databases and keeps remote TLS verified', () => {
  const previous = process.env.ALLOW_LOCAL_DATABASE;
  try {
    delete process.env.ALLOW_LOCAL_DATABASE;
    expect(databaseConnection('postgresql://127.0.0.1/test').ssl).toEqual({ rejectUnauthorized: true });
    process.env.ALLOW_LOCAL_DATABASE = '1';
    expect(databaseConnection('postgresql://127.0.0.1/test').ssl).toBe(false);
    const remote = databaseConnection('postgresql://example.neon.tech/test?sslmode=no-verify');
    expect(remote.ssl).toEqual({ rejectUnauthorized: true });
    expect(remote.url).not.toContain('sslmode');
  } finally {
    if (previous === undefined) delete process.env.ALLOW_LOCAL_DATABASE;
    else process.env.ALLOW_LOCAL_DATABASE = previous;
  }
});
