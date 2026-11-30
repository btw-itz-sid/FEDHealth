import { createCipheriv, createDecipheriv, randomBytes, scryptSync } from 'crypto';

const MAGIC = Buffer.from('FHBK01');
export function sealBackup(content: Buffer, password: string) {
  if (password.length < 32) throw new Error('Use a backup key of at least 32 characters');
  const salt = randomBytes(16), iv = randomBytes(12), key = scryptSync(password, salt, 32);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  cipher.setAAD(MAGIC);
  const encrypted = Buffer.concat([cipher.update(content), cipher.final()]);
  return Buffer.concat([MAGIC, salt, iv, cipher.getAuthTag(), encrypted]);
}
export function openBackup(envelope: Buffer, password: string) {
  if (envelope.length < 50 || !envelope.subarray(0, 6).equals(MAGIC)) throw new Error('Unsupported backup envelope');
  const key = scryptSync(password, envelope.subarray(6, 22), 32);
  const decipher = createDecipheriv('aes-256-gcm', key, envelope.subarray(22, 34));
  decipher.setAAD(MAGIC); decipher.setAuthTag(envelope.subarray(34, 50));
  return Buffer.concat([decipher.update(envelope.subarray(50)), decipher.final()]);
}
