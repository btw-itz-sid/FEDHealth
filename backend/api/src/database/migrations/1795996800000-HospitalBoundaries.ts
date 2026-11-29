import { MigrationInterface, QueryRunner } from 'typeorm';

export class HospitalBoundaries1795996800000 implements MigrationInterface {
  async up(runner: QueryRunner): Promise<void> {
    await runner.query(`CREATE TABLE hospitals (id uuid PRIMARY KEY DEFAULT uuid_generate_v4(), name varchar(160) NOT NULL, "createdAt" timestamp NOT NULL DEFAULT now())`);
    for (const table of ['users', 'datasets', 'experiments', 'ml_models']) {
      await runner.query(`ALTER TABLE "${table}" ADD COLUMN "hospitalId" uuid NULL REFERENCES hospitals(id) ON DELETE RESTRICT`);
      await runner.query(`CREATE INDEX "IDX_${table}_hospitalId" ON "${table}" ("hospitalId")`);
    }
    // No automatic backfill: legacy shared data remains administrator-only.
  }
  async down(runner: QueryRunner): Promise<void> {
    for (const table of ['ml_models', 'experiments', 'datasets', 'users']) {
      await runner.query(`ALTER TABLE "${table}" DROP COLUMN "hospitalId"`);
    }
    await runner.query('DROP TABLE hospitals');
  }
}
