import { Body, Controller, Get, Post, UseGuards, Req } from '@nestjs/common';
import { IsString, MaxLength, MinLength } from 'class-validator';
import { Transform } from 'class-transformer';
import { Request } from 'express';
import { JwtAuthGuard } from '../auth/guards/jwt-auth.guard';
import { Roles, RolesGuard } from '../auth/guards/roles.guard';
import { UserRole } from './entities/user.entity';
import { UsersService } from './users.service';

class CreateHospitalDto {
  @Transform(({ value }) => typeof value === 'string' ? value.trim() : value)
  @IsString() @MinLength(2) @MaxLength(160) name: string;
}

@Controller('hospitals')
@UseGuards(JwtAuthGuard, RolesGuard)
@Roles(UserRole.ADMIN)
export class HospitalsController {
  constructor(private readonly users: UsersService) {}
  @Get() list() { return this.users.listHospitals(); }
  @Post() create(@Body() dto: CreateHospitalDto, @Req() req: Request) {
    return this.users.createHospital(dto.name, (req.user as any).id);
  }
}
