import { MigrationInterface, QueryRunner } from 'typeorm';

/** Reviewed models that people may choose for an assessment. The active model stays the default. */
export class ReleasedModels1796083200000 implements MigrationInterface {
  async up(runner: QueryRunner): Promise<void> {
    await runner.query(`ALTER TABLE ml_models ADD COLUMN "isReleased" boolean NOT NULL DEFAULT false`);
    await runner.query(`UPDATE ml_models SET "isReleased" = true WHERE "isActive" = true`);
  }
  async down(runner: QueryRunner): Promise<void> {
    await runner.query(`ALTER TABLE ml_models DROP COLUMN "isReleased"`);
  }
}
