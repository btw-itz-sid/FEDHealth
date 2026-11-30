import { openBackup, sealBackup } from './backup-envelope';
it('round-trips encrypted binary database/artifact backups and rejects tampering or a wrong key', () => {
  const secret = 'test-only-'.repeat(5), content = Buffer.from([0, 255, 21, 0, 9]);
  const encrypted = sealBackup(content, secret);
  expect(openBackup(encrypted, secret)).toEqual(content);
  expect(sealBackup(content, secret)).not.toEqual(encrypted);
  expect(() => openBackup(encrypted, 'different-key-'.repeat(4))).toThrow();
  encrypted[encrypted.length - 1] ^= 1;
  expect(() => openBackup(encrypted, secret)).toThrow();
});
