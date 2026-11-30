import { MigrationInterface, QueryRunner } from 'typeorm';
export class NetworkFederation1795996801000 implements MigrationInterface {
  async up(runner: QueryRunner): Promise<void> {
    await runner.query(`CREATE TABLE federation_sessions (
      id uuid PRIMARY KEY DEFAULT uuid_generate_v4(), name varchar(160) NOT NULL,
      "createdBy" uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
      status varchar NOT NULL DEFAULT 'training', "currentRound" integer NOT NULL DEFAULT 1,
      "numRounds" integer NOT NULL, config jsonb NOT NULL, participants jsonb NOT NULL,
      "secretHashes" jsonb NOT NULL, parameters jsonb NOT NULL,
      updates jsonb NOT NULL DEFAULT '{}', "trainingCounts" jsonb NOT NULL DEFAULT '{}',
      evaluations jsonb NOT NULL DEFAULT '{}', rounds jsonb NOT NULL DEFAULT '[]', "modelId" varchar,
      "expiresAt" timestamptz NOT NULL, "createdAt" timestamptz NOT NULL DEFAULT now(), "updatedAt" timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT federation_rounds CHECK ("numRounds" BETWEEN 1 AND 50 AND "currentRound" >= 1)
    )`);
  }
  async down(): Promise<void> { throw new Error('Federation history is retained. Restore a verified database backup instead of dropping it.'); }
}
