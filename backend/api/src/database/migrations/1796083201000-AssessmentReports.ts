import { MigrationInterface, QueryRunner } from 'typeorm';

/** Preserve the actual model cutoff and comparison group alongside owned saved estimates. */
export class AssessmentReports1796083201000 implements MigrationInterface {
  async up(runner: QueryRunner): Promise<void> {
    await runner.query(`ALTER TABLE predictions ADD COLUMN "modelType" varchar, ADD COLUMN "decisionThreshold" double precision, ADD COLUMN "comparisonId" uuid`);
    await runner.query(`CREATE INDEX "IDX_predictions_comparisonId" ON predictions ("comparisonId")`);
  }
  async down(runner: QueryRunner): Promise<void> {
    await runner.query(`DROP INDEX "IDX_predictions_comparisonId"`);
    await runner.query(`ALTER TABLE predictions DROP COLUMN "comparisonId", DROP COLUMN "decisionThreshold", DROP COLUMN "modelType"`);
  }
}
