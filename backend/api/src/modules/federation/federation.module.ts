import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { Hospital } from '../users/entities/hospital.entity';
import { ModelsModule } from '../models/models.module';
import { FederationSession } from './entities/federation-session.entity';
import { FederationService } from './federation.service';
import { FederationController, FederationClientController } from './federation.controller';

@Module({ imports: [TypeOrmModule.forFeature([FederationSession, Hospital]), ModelsModule],
  controllers: [FederationController, FederationClientController], providers: [FederationService] })
export class FederationModule {}
