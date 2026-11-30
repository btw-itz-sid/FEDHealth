import { DataSource } from 'typeorm';
import { ConfigService } from '@nestjs/config';
import { Controller, Get, ServiceUnavailableException } from '@nestjs/common';
import { ApiTags, ApiOperation } from '@nestjs/swagger';
import { mlRequestOptions } from '../../config/security';

@ApiTags('Health')
@Controller()
export class HealthController {
  constructor(private readonly database: DataSource, private readonly config: ConfigService) {}

  @Get('/health/assessment')
  async assessmentReady() {
    try {
      const [active] = await this.database.query('SELECT "modelId" FROM ml_models WHERE "isActive" = true AND status = $1 LIMIT 1', ['ready']);
      if (!active) throw new Error('No active model');
      const response = await fetch(`${this.config.get('ML_SERVICE_URL', 'http://127.0.0.1:8000')}/api/v1/ml/models`, mlRequestOptions(this.config, 3000));
      if (!response.ok) throw new Error('ML model listing unavailable');
      const listing = await response.json();
      if (!Array.isArray(listing.models) || !listing.models.some((model: { model_id?: string }) => model.model_id === active.modelId)) throw new Error('Active files unavailable');
      return { status: 'ready' };
    } catch { throw new ServiceUnavailableException('The active research assessment model is unavailable'); }
  }

  @Get('/health/ready')
  async ready() {
    try {
      await this.database.query('SELECT 1');
      const response = await fetch(`${this.config.get('ML_SERVICE_URL', 'http://127.0.0.1:8000')}/api/v1/health`, { signal: AbortSignal.timeout(3000) });
      if (!response.ok) throw new Error('ML unavailable');
      return { status: 'ready' };
    } catch { throw new ServiceUnavailableException('Service is starting or temporarily unavailable'); }
  }

  @Get('/health')
  @ApiOperation({ summary: 'API health check' })
  async healthCheck() {
    return {
      status: 'healthy',
      service: 'fedhealth-api',
      version: '0.1.0',
      timestamp: new Date().toISOString(),
    };
  }
}
