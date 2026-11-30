import { Module } from '@nestjs/common';
import { TypeOrmModule } from '@nestjs/typeorm';
import { User } from './entities/user.entity';
import { Hospital } from './entities/hospital.entity';
import { HospitalsController } from './hospitals.controller';
import { UsersService } from './users.service';
import { UsersController } from './users.controller';
import { AuditModule } from '../audit/audit.module';

@Module({
  imports: [TypeOrmModule.forFeature([User, Hospital]), AuditModule],
  controllers: [UsersController, HospitalsController],
  providers: [UsersService],
  exports: [UsersService],
})
export class UsersModule {}
